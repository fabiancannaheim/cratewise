//! Cratewise's window. Everything the app does is in the Python backend; this opens a
//! window on it, keeps outside links out of it, and starts and ends the two together.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod dragging;
mod links;
mod updates;

use std::path::PathBuf;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use backend::{Backend, Event};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, RunEvent, State, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_opener::OpenerExt;
use tauri_plugin_window_state::{AppHandleExt, StateFlags};

#[derive(Clone, Copy, PartialEq, Debug)]
enum Phase {
    Starting,
    Running,
    Failed,
    /// Asked the backend whether something is running, or the user whether to quit.
    Asking,
    Stopping,
}

struct Shell {
    phase: Mutex<Phase>,
    error: Mutex<Option<String>>,
    log_dir: Mutex<Option<PathBuf>>,
    /// Address of the backend, once it runs.
    server: Mutex<Option<Url>>,
    start_page: Mutex<Option<Url>>,
}

fn phase(app: &AppHandle) -> Phase {
    *app.state::<Shell>().phase.lock().unwrap()
}

fn set_phase(app: &AppHandle, phase: Phase) {
    *app.state::<Shell>().phase.lock().unwrap() = phase;
}

// --- what the pages may ask for -------------------------------------------------------

#[derive(serde::Serialize)]
struct Startup {
    error: Option<String>,
}

#[tauri::command]
fn startup(shell: State<Shell>) -> Startup {
    Startup {
        error: shell.error.lock().unwrap().clone(),
    }
}

#[tauri::command]
fn retry(app: AppHandle) {
    if phase(&app) == Phase::Failed {
        start_backend(&app);
    }
}

#[tauri::command]
fn open_logs(app: AppHandle, shell: State<Shell>) {
    if let Some(dir) = shell.log_dir.lock().unwrap().as_ref() {
        let _ = app.opener().open_path(dir.to_string_lossy(), None::<&str>);
    }
}

#[tauri::command]
async fn pick_folder(app: AppHandle, start: Option<String>) -> Option<String> {
    let mut dialog = app.dialog().file().set_title("Choose a folder");
    if let Some(window) = app.get_webview_window("main") {
        dialog = dialog.set_parent(&window);
    }
    if let Some(dir) = start.map(PathBuf::from).filter(|d| d.is_dir()) {
        dialog = dialog.set_directory(dir);
    }
    let picked = dialog.blocking_pick_folder()?.into_path().ok()?;
    Some(picked.to_string_lossy().into_owned())
}

// --- the backend ----------------------------------------------------------------------

fn start_backend(app: &AppHandle) {
    let shell = app.state::<Shell>();
    set_phase(app, Phase::Starting);
    *shell.error.lock().unwrap() = None;
    let handle = app.clone();
    let command = backend::command(app.path().resource_dir().ok());
    let started = app
        .state::<Backend>()
        .start(command, move |event| on_event(&handle, event));
    if let Err(e) = started {
        fail(app, format!("A part of the program is missing or blocked ({e}). Installing Cratewise again should fix it."));
    }
}

fn on_event(app: &AppHandle, event: Event) {
    let shell = app.state::<Shell>();
    match event {
        Event::Ready { url, log_dir } => {
            *shell.log_dir.lock().unwrap() = Some(log_dir.into());
            let Ok(url) = Url::parse(&url) else {
                return fail(app, "The backend gave no usable address.".into());
            };
            *shell.server.lock().unwrap() = Some(url.clone());
            if phase(app) == Phase::Starting {
                set_phase(app, Phase::Running);
                if let Some(window) = app.get_webview_window("main") {
                    let _ = window.navigate(links::fresh(url));
                }
            }
        }
        Event::Error { message, log_dir } => {
            if !log_dir.is_empty() {
                *shell.log_dir.lock().unwrap() = Some(log_dir.into());
            }
            fail(app, message);
        }
        Event::Busy { question: None } => quit(app),
        Event::Busy {
            question: Some(text),
        } => ask_to_quit(app, text),
        Event::Update { problem } => {
            if let Some(waiting) = app.state::<updates::Waiting>().0.lock().unwrap().take() {
                let _ = waiting.send(problem);
            }
        }
        Event::Gone => match phase(app) {
            Phase::Stopping | Phase::Failed => {}
            _ => fail(
                app,
                "Cratewise stopped unexpectedly. The log files say more.".into(),
            ),
        },
    }
}

/// Show the start page with what went wrong.
fn fail(app: &AppHandle, message: String) {
    let shell = app.state::<Shell>();
    *shell.error.lock().unwrap() = Some(message);
    *shell.server.lock().unwrap() = None;
    set_phase(app, Phase::Failed);
    let page = shell.start_page.lock().unwrap().clone();
    if let (Some(window), Some(page)) = (app.get_webview_window("main"), page) {
        if window.url().map(|now| now != page).unwrap_or(true) {
            let _ = window.navigate(page);
        }
    }
}

/// Before an update replaces the program: no job runs, the database is copied, and the
/// backend has ended. Blocks.
fn prepare_update(app: &AppHandle) -> Result<(), String> {
    if phase(app) != Phase::Running {
        return Err("Cratewise is busy. Try again in a moment.".into());
    }
    updates::ask_backend(app)?;
    set_phase(app, Phase::Stopping);
    let _ = app.save_window_state(window_flags());
    app.state::<Backend>().stop();
    Ok(())
}

// --- quitting -------------------------------------------------------------------------

fn wants_to_quit(app: &AppHandle) {
    match phase(app) {
        Phase::Running => {
            set_phase(app, Phase::Asking);
            if !app.state::<Backend>().say("quit?") {
                return quit(app);
            }
            // A backend that doesn't answer must not keep the window open for ever.
            let app = app.clone();
            thread::spawn(move || {
                thread::sleep(Duration::from_secs(5));
                let waiting =
                    phase(&app) == Phase::Asking && !*app.state::<QuestionOpen>().0.lock().unwrap();
                if waiting {
                    quit(&app);
                }
            });
        }
        Phase::Asking | Phase::Stopping => {}
        Phase::Starting | Phase::Failed => quit(app),
    }
}

struct QuestionOpen(Mutex<bool>);

fn ask_to_quit(app: &AppHandle, text: String) {
    *app.state::<QuestionOpen>().0.lock().unwrap() = true;
    let handle = app.clone();
    let mut dialog = app
        .dialog()
        .message(text)
        .title("Quit Cratewise?")
        .kind(MessageDialogKind::Warning)
        .buttons(MessageDialogButtons::OkCancelCustom(
            "Quit".into(),
            "Keep running".into(),
        ));
    if let Some(window) = app.get_webview_window("main") {
        dialog = dialog.parent(&window);
    }
    dialog.show(move |yes| {
        *handle.state::<QuestionOpen>().0.lock().unwrap() = false;
        if yes {
            quit(&handle);
        } else if phase(&handle) == Phase::Asking {
            set_phase(&handle, Phase::Running);
        }
    });
}

fn quit(app: &AppHandle) {
    if phase(app) == Phase::Stopping {
        return;
    }
    set_phase(app, Phase::Stopping);
    let _ = app.save_window_state(window_flags());
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.hide();
    }
    let app = app.clone();
    thread::spawn(move || {
        app.state::<Backend>().stop();
        app.exit(0);
    });
}

// --- the window -----------------------------------------------------------------------

fn window_flags() -> StateFlags {
    StateFlags::SIZE | StateFlags::POSITION | StateFlags::MAXIMIZED
}

fn open_window(app: &AppHandle) -> tauri::Result<()> {
    let nav = app.clone();
    let popup = app.clone();
    let window = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
        .title("Cratewise")
        .inner_size(1440.0, 900.0)
        .min_inner_size(1024.0, 700.0)
        .center()
        .background_color(tauri::window::Color(18, 19, 20, 255))
        .on_navigation(move |url| {
            let server = nav.state::<Shell>().server.lock().unwrap().clone();
            if links::stays_inside(url, server.as_ref()) {
                return true;
            }
            open_outside(&nav, url);
            false
        })
        .on_new_window(move |url, _| {
            open_outside(&popup, &url);
            NewWindowResponse::Deny
        })
        .build()?;
    *app.state::<Shell>().start_page.lock().unwrap() = window.url().ok();
    Ok(())
}

fn open_outside(app: &AppHandle, url: &Url) {
    if links::may_open_outside(url) {
        let _ = app.opener().open_url(url.as_str(), None::<&str>);
    }
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .manage(updates::Waiting::default())
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(window_flags())
                .build(),
        )
        .manage(Backend::default())
        .manage(QuestionOpen(Mutex::new(false)))
        .manage(Shell {
            phase: Mutex::new(Phase::Starting),
            error: Mutex::new(None),
            log_dir: Mutex::new(None),
            server: Mutex::new(None),
            start_page: Mutex::new(None),
        })
        .invoke_handler(tauri::generate_handler![
            startup,
            retry,
            open_logs,
            pick_folder,
            updates::update_check,
            updates::update_install,
            dragging::drag_file
        ])
        .setup(|app| {
            open_window(app.handle())?;
            start_backend(app.handle());
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                wants_to_quit(window.app_handle());
            }
        })
        .build(tauri::generate_context!())
        .expect("Cratewise's window can't start")
        .run(|app, event| {
            if let RunEvent::ExitRequested { api, code, .. } = event {
                // Cmd+Q and the like; our own exit carries a code.
                if code.is_none() {
                    api.prevent_exit();
                    wants_to_quit(app);
                }
            }
        });
}
