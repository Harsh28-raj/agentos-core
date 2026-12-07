//! Global shortcut registration (SPEC-P1.5). The shortcut opens the radial menu at the pointer (SPEC-P6.1).

use std::sync::Mutex;

use tauri::{AppHandle, Manager};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, Shortcut, ShortcutState};

use crate::brand::DISPLAY_NAME;

pub const DEFAULT_GLOBAL_SHORTCUT: &str = "Ctrl+Shift+Space";

/// Tracks the process-local shortcut that is currently registered.
pub struct ShortcutRegistration(Mutex<Option<String>>);

impl ShortcutRegistration {
    pub fn new() -> Self {
        Self(Mutex::new(None))
    }
}

/// Shows and focuses the main window, returning a friendly IPC error when it is unavailable.
pub fn show_main_window(app: &AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "The main window is unavailable.".to_string())?;
    window
        .show()
        .map_err(|error| format!("Could not show {DISPLAY_NAME}: {error}"))?;
    crate::orb::on_main_shown(app); // SPEC-P6.2
    window
        .set_focus()
        .map_err(|error| format!("Could not focus {DISPLAY_NAME}: {error}"))
}

/// Hides the main window without stopping the desktop shell or its backend.
pub fn hide_main_window(app: &AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "The main window is unavailable.".to_string())?;
    window
        .hide()
        .map_err(|error| format!("Could not hide {DISPLAY_NAME}: {error}"))?;
    crate::orb::on_main_hidden(app); // the floating orb takes over (SPEC-P6.2)
    Ok(())
}

/// Toggles visibility, focusing the window whenever it becomes visible.
pub fn toggle_main_window(app: &AppHandle) -> Result<(), String> {
    let window = app
        .get_webview_window("main")
        .ok_or_else(|| "The main window is unavailable.".to_string())?;
    if window
        .is_visible()
        .map_err(|error| format!("Could not read window visibility: {error}"))?
    {
        return hide_main_window(app);
    }
    show_main_window(app)
}

/// Registers a shortcut after validating it without exposing platform error details to the UI.
pub fn set_global_shortcut(
    app: &AppHandle,
    registration: &ShortcutRegistration,
    shortcut: &str,
) -> Result<String, String> {
    parse_shortcut(shortcut)?;
    let mut current = registration
        .0
        .lock()
        .map_err(|_| "Shortcut state is unavailable.".to_string())?;
    if current.as_deref() == Some(shortcut) {
        return Ok(shortcut.to_string());
    }

    app.global_shortcut()
        .on_shortcut(shortcut, |app, _, event| {
            if event.state == ShortcutState::Pressed {
                crate::overlay::toggle_radial(app);
            }
        })
        .map_err(|_| "That shortcut is unavailable. Choose a different combination.".to_string())?;

    if let Some(previous) = current.as_deref() {
        app.global_shortcut()
            .unregister(previous)
            .map_err(|_| "Could not replace the current shortcut.".to_string())?;
    }
    *current = Some(shortcut.to_string());
    Ok(shortcut.to_string())
}

fn parse_shortcut(shortcut: &str) -> Result<Shortcut, String> {
    shortcut
        .parse()
        .map_err(|_| "Enter a valid shortcut, such as Ctrl+Shift+Space.".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_shortcut_is_valid() {
        assert!(parse_shortcut(DEFAULT_GLOBAL_SHORTCUT).is_ok());
    }

    #[test]
    fn invalid_shortcut_has_a_friendly_error() {
        assert_eq!(
            parse_shortcut("not a shortcut"),
            Err("Enter a valid shortcut, such as Ctrl+Shift+Space.".into())
        );
    }
}
