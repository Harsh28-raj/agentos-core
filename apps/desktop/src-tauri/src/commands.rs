//! Tauri commands the UI can call. Thin: each one gathers data and returns it; logic lives elsewhere.
//! TypeScript wrappers live in `src/lib/tauri.ts` (the only place the UI calls `invoke`).

use serde::Serialize;
use tauri::State;

use crate::sidecar::{BackendStatus, Supervisor};
use crate::{
    shortcut::{self, ShortcutRegistration},
    tray,
};

#[derive(Debug, Serialize, PartialEq, Eq)]
pub struct AppInfo {
    pub version: String,
    pub os: String,
}

/// Shell version and operating system, shown on the home panel and in diagnostics.
#[tauri::command]
pub fn app_info() -> AppInfo {
    AppInfo {
        version: env!("CARGO_PKG_VERSION").to_string(),
        os: std::env::consts::OS.to_string(),
    }
}

/// Current backend state; `baseUrl` and `token` only when it is ready (SPEC-P1.3).
#[tauri::command]
pub fn backend_status(supervisor: State<'_, Supervisor>) -> BackendStatus {
    supervisor.status()
}

/// Stops the backend if it runs and starts it again (the UI's Retry button).
#[tauri::command]
pub async fn restart_backend(supervisor: State<'_, Supervisor>) -> Result<(), String> {
    supervisor.start().await;
    Ok(())
}

/// Reads the current user's native launch-at-login setting.
#[tauri::command]
pub fn get_autostart(app: tauri::AppHandle) -> Result<bool, String> {
    tray::autostart_enabled(&app)
}

/// Enables or disables native launch-at-login and returns the resulting state.
#[tauri::command]
pub fn set_autostart(app: tauri::AppHandle, enabled: bool) -> Result<bool, String> {
    tray::set_autostart(&app, enabled)
}

/// Replaces the desktop-wide main-window shortcut after validating its accelerator string.
#[tauri::command]
pub fn set_global_shortcut(
    app: tauri::AppHandle,
    registration: State<'_, ShortcutRegistration>,
    shortcut: String,
) -> Result<String, String> {
    shortcut::set_global_shortcut(&app, &registration, &shortcut)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn app_info_reports_crate_version_and_os() {
        let info = app_info();
        assert_eq!(info.version, env!("CARGO_PKG_VERSION"));
        assert!(!info.os.is_empty());
    }
}
