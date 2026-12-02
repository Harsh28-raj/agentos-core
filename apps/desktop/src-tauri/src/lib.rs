//! Desktop shell entry point. Wiring only (SPEC-P1.1): each concern lives in its own module.
//! All product logic stays in the Python backend or the React UI (FINAL_PLAN §3, rule 1).

mod brand;
mod commands;
mod shortcut;
mod sidecar;
mod tray;

use std::sync::Arc;

use tauri::{Emitter, Manager, RunEvent};

use sidecar::{BackendStatus, StatusSink, Supervisor};

/// Event the UI listens to for backend state changes (SPEC-P1.3).
pub const BACKEND_STATUS_EVENT: &str = "backend://status";

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(
            tauri_plugin_autostart::Builder::new()
                .arg("--hidden")
                .build(),
        )
        .setup(|app| {
            app.manage(shortcut::ShortcutRegistration::new());
            tray::install(app.handle())?;
            let registration = app.state::<shortcut::ShortcutRegistration>();
            if let Err(error) = shortcut::set_global_shortcut(
                app.handle(),
                &registration,
                shortcut::DEFAULT_GLOBAL_SHORTCUT,
            ) {
                log::warn!("Global shortcut is unavailable: {error}");
            }
            let handle = app.handle().clone();
            let sink: StatusSink = Arc::new(move |status: &BackendStatus| {
                tray::update_backend_status(&handle, status);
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
            commands::restart_backend,
            commands::get_autostart,
            commands::set_autostart,
            commands::set_global_shortcut
        ])
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                api.prevent_close();
                let _ = shortcut::hide_main_window(window.app_handle());
            }
        })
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
