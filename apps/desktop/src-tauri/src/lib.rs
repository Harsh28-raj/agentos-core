//! Desktop shell entry point. Wiring only (SPEC-P1.1): each concern lives in its own module.
//! All product logic stays in the Python backend or the React UI (FINAL_PLAN §3, rule 1).

mod brand;
mod commands;
mod geometry;
mod gpu;
mod orb;
mod overlay;
mod shortcut;
mod sidecar;
mod tray;
mod updater;

use std::sync::Arc;

use tauri::{Emitter, Manager, RunEvent};

use sidecar::{BackendStatus, StatusSink, Supervisor};

/// Event the UI listens to for backend state changes (SPEC-P1.3).
pub const BACKEND_STATUS_EVENT: &str = "backend://status";

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    gpu::prefer_dedicated();
    let context = tauri::generate_context!();
    // Only release builds merged with tauri.updater.conf.json and the owner's key can update (SPEC-P7.1).
    let updates_enabled = updater::is_configured(context.config().plugins.0.get("updater"));
    let mut builder = tauri::Builder::default();
    if updates_enabled {
        builder = builder.plugin(tauri_plugin_updater::Builder::new().build());
    }
    let app = builder
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(
            tauri_plugin_autostart::Builder::new()
                .arg("--hidden")
                .build(),
        )
        .setup(move |app| {
            app.manage(shortcut::ShortcutRegistration::new());
            app.manage(orb::OrbState::new());
            app.manage(updater::Updates::new(updates_enabled));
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
            if updates_enabled {
                updater::spawn_background_checks(app.handle().clone());
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            commands::app_info,
            commands::backend_status,
            commands::restart_backend,
            commands::get_autostart,
            commands::set_autostart,
            commands::set_global_shortcut,
            commands::radial_choose,
            commands::radial_hide,
            commands::orb_expand,
            commands::orb_open_main,
            commands::set_orb_enabled,
            commands::update_check,
            commands::update_install
        ])
        .on_window_event(|window, event| match event {
            // Closing hides: the main window stays in the tray, the radial menu is reused (SPEC-P6.1).
            tauri::WindowEvent::CloseRequested { api, .. } => {
                api.prevent_close();
                if window.label() == overlay::RADIAL_LABEL {
                    overlay::hide_radial(window.app_handle());
                } else {
                    let _ = shortcut::hide_main_window(window.app_handle());
                }
            }
            // Minimizing the main window shows the orb; restoring it hides the orb (SPEC-P6.2).
            tauri::WindowEvent::Resized(_) if window.label() == "main" => {
                if window.is_minimized().unwrap_or(false) {
                    orb::on_main_hidden(window.app_handle());
                } else if window.is_visible().unwrap_or(false) {
                    orb::on_main_shown(window.app_handle());
                }
            }
            // A click outside the radial menu closes it.
            tauri::WindowEvent::Focused(false) if window.label() == overlay::RADIAL_LABEL => {
                overlay::hide_radial(window.app_handle());
            }
            _ => {}
        })
        .build(context)
        .expect("error while building the desktop shell"); // startup invariant: nothing to recover to

    app.run(|app, event| {
        if let RunEvent::Exit = event {
            // Stop the backend before the process ends (the Job Object is the safety net if this is skipped).
            let supervisor = app.state::<Supervisor>().inner().clone();
            tauri::async_runtime::block_on(async move { supervisor.stop().await });
        }
    });
}
