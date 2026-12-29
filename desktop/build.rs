fn main() {
    // Only these commands exist for the pages; which page may call which is in capabilities/.
    let commands = &["pick_folder", "startup", "retry", "open_logs", "update_check", "update_install", "drag_file"];
    tauri_build::try_build(
        tauri_build::Attributes::new()
            .app_manifest(tauri_build::AppManifest::new().commands(commands)),
    )
    .expect("tauri build failed");
}
