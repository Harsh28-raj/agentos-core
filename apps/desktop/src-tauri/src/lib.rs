//! Desktop shell entry point. Wiring only (SPEC-P1.1): each concern lives in its own module
//! (commands now; sidecar, tray, shortcut, secrets in later steps). All product logic stays in the
//! Python backend or the React UI (FINAL_PLAN §3, rule 1).

mod commands;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![commands::app_info])
        .run(tauri::generate_context!())
        .expect("error while running the desktop shell"); // startup invariant: nothing to recover to
}
