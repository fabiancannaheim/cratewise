//! Updates inside the app: look, download, check the signature, then let the backend finish
//! and copy its database before anything is replaced.

use std::sync::mpsc;
use std::time::Duration;

use serde::Serialize;
use tauri::{AppHandle, Manager, Url};
use tauri_plugin_updater::{Update, UpdaterExt};

/// Public half of the key that signs updates (docs/SIGNING.md). A build without it can't
/// update itself and says so.
const KEY: Option<&str> = option_env!("CRATEWISE_UPDATE_KEY");
const FOLDER: &str = match option_env!("CRATEWISE_UPDATE_URL") {
    Some(url) => url,
    None => "https://github.com/fabiancannaheim/cratewise/releases/download/updates",
};

#[derive(Serialize)]
pub struct Info {
    /// This build is able to update itself.
    possible: bool,
    current: String,
    version: Option<String>,
    notes: Option<String>,
}

/// Test versions (0.2.0-beta.1) also hear about newer test versions.
fn list_for(version: &str) -> &'static str {
    if version.contains('-') {
        "beta.json"
    } else {
        "stable.json"
    }
}

fn key() -> Option<&'static str> {
    KEY.map(str::trim).filter(|k| !k.is_empty())
}

async fn look(app: &AppHandle) -> Result<Option<Update>, String> {
    let Some(key) = key() else { return Ok(None) };
    let version = app.package_info().version.to_string();
    let url = Url::parse(&format!("{FOLDER}/{}", list_for(&version))).map_err(|e| e.to_string())?;
    app.updater_builder()
        .pubkey(key)
        .endpoints(vec![url])
        .map_err(|e| e.to_string())?
        .timeout(Duration::from_secs(20))
        .build()
        .map_err(|e| e.to_string())?
        .check()
        .await
        .map_err(|e| format!("Couldn't look for updates: {e}"))
}

#[tauri::command]
pub async fn update_check(app: AppHandle) -> Result<Info, String> {
    let found = look(&app).await?;
    Ok(Info {
        possible: key().is_some(),
        current: app.package_info().version.to_string(),
        version: found.as_ref().map(|u| u.version.clone()),
        notes: found.and_then(|u| u.body),
    })
}

#[tauri::command]
pub async fn update_install(app: AppHandle) -> Result<(), String> {
    let update = look(&app).await?.ok_or("There is no newer version.")?;
    // The signature is checked at the end of the download; a wrong one is an error here.
    let package = update
        .download(|_, _| {}, || {})
        .await
        .map_err(|e| format!("The download failed, nothing was changed: {e}"))?;
    let worker = app.clone();
    tauri::async_runtime::spawn_blocking(move || {
        crate::prepare_update(&worker)?;
        // On Windows this starts the installer and ends the program.
        if let Err(e) = update.install(package) {
            crate::start_backend(&worker);
            return Err(format!("The update couldn't be installed: {e}"));
        }
        worker.restart()
    })
    .await
    .map_err(|e| e.to_string())?
}

/// What the backend says to "update?": nothing, or why not now.
pub type Answer = Option<String>;

#[derive(Default)]
pub struct Waiting(pub std::sync::Mutex<Option<mpsc::Sender<Answer>>>);

pub fn ask_backend(app: &AppHandle) -> Result<(), String> {
    let (sender, receiver) = mpsc::channel();
    *app.state::<Waiting>().0.lock().unwrap() = Some(sender);
    if !app.state::<crate::backend::Backend>().say("update?") {
        return Err("Cratewise isn't running properly. Restart it and try again.".into());
    }
    match receiver.recv_timeout(Duration::from_secs(120)) {
        Ok(None) => Ok(()),
        Ok(Some(problem)) => Err(problem),
        Err(_) => Err("Cratewise didn't answer. Nothing was changed.".into()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_versions_follow_the_beta_list() {
        assert_eq!(list_for("0.2.0-beta.1"), "beta.json");
        assert_eq!(list_for("0.2.0"), "stable.json");
    }
}
