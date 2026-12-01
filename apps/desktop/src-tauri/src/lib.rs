//! Desktop shell entry point. Wiring only (SPEC-P1.1): each concern lives in its own module.
//! All product logic stays in the Python backend or the React UI (FINAL_PLAN §3, rule 1).

mod brand;
mod commands;
mod sidecar;

use std::sync::Arc;

use tauri::{Emitter, Manager, RunEvent};

use sidecar::{BackendStatus, StatusSink, Supervisor};

/// Event the UI listens to for backend state changes (SPEC-P1.3).
pub const BACKEND_STATUS_EVENT: &str = "backend://status";

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let handle = app.handle().clone();
            let sink: StatusSink = Arc::new(move |status: &BackendStatus| {
                let _ = handle.emit(BACKEND_STATUS_EVENT, status);
            });
            let supervisor = Supervisor::new(sink);
            app.manage(supervisor.clone());
            tauri::async_runtime::spawn(async move { supervisor.start().await });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::app_info,
            commands::backend_status,
            commands::restart_backend
        ])
        .build(tauri::generate_context!())
        .expect("error while building the desktop shell"); // startup invariant: nothing to recover to

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            // Stop the backend before the process ends (the Job Object is the safety net if this is skipped).
            let supervisor = app.state::<Supervisor>().inner().clone();
            tauri::async_runtime::block_on(async move { supervisor.stop().await });
        }
    });
}
