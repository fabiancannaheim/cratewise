//! Dragging a sound out of the window, into Ableton Live or a folder (D-100). The file is only ever
//! copied or opened by the other program: moving isn't offered to it, so the original stays.

use std::path::{Path, PathBuf};
use tauri::{AppHandle, WebviewWindow};

const SOUNDS: [&str; 9] = ["mp3", "wav", "aiff", "aif", "flac", "m4a", "aac", "ogg", "opus"];

/// Only a sound that exists, named in full: the page can't hand out anything else.
pub fn may_drag(path: &Path) -> bool {
    path.is_absolute()
        && path
            .extension()
            .and_then(|e| e.to_str())
            .is_some_and(|e| SOUNDS.contains(&e.to_ascii_lowercase().as_str()))
        && path.is_file()
}

#[tauri::command]
pub fn drag_file(app: AppHandle, window: WebviewWindow, path: String) -> Result<(), String> {
    let path = PathBuf::from(path);
    if !may_drag(&path) {
        return Err("This file can't be dragged.".into());
    }
    app.run_on_main_thread(move || {
        #[cfg(target_os = "linux")]
        let Ok(window) = window.gtk_window() else {
            return;
        };
        let started = drag::start_drag(
            &window,
            drag::DragItem::Files(vec![path]),
            drag::Image::Raw(include_bytes!("../icons/drag.png").to_vec()),
            |_, _| {},
            drag::Options {
                skip_animatation_on_cancel_or_failure: false,
                mode: drag::DragMode::Copy,
            },
        );
        if let Err(e) = started {
            eprintln!("dragging a file: {e}");
        }
    })
    .map_err(|e| e.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_sounds_that_exist() {
        let folder = std::env::temp_dir().join(format!("cratewise-drag-{}", std::process::id()));
        std::fs::create_dir_all(folder.join("folder.wav")).unwrap();
        for name in ["Kick ü.WAV", "notes.txt", "none"] {
            std::fs::write(folder.join(name), b"x").unwrap();
        }
        assert!(may_drag(&folder.join("Kick ü.WAV")));
        for wrong in ["notes.txt", "none", "gone.wav", "folder.wav"] {
            assert!(!may_drag(&folder.join(wrong)), "{wrong}");
        }
        assert!(!may_drag(Path::new("Kick.wav")));
        std::fs::remove_dir_all(folder).unwrap();
    }
}
