//! System-tray menu and autostart controls for SPEC-P1.5.

use tauri::{
    AppHandle, Manager,
    menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem},
    tray::TrayIconBuilder,
};
use tauri_plugin_autostart::ManagerExt;

use crate::brand::DISPLAY_NAME;
use crate::shortcut::show_main_window;
use crate::sidecar::{BackendStatus, State};

const TRAY_ID: &str = "agentos-tray";
const SHOW_ID: &str = "show";
const AUTOSTART_ID: &str = "autostart";
const QUIT_ID: &str = "quit";

/// The tray actions selected by their stable, internal menu IDs.
#[derive(Debug, PartialEq, Eq)]
enum TrayAction {
    Show,
    ToggleAutostart,
    Quit,
}

/// Menu controls that must remain in sync with shell state after installation.
pub struct TrayControls {
    backend: MenuItem<tauri::Wry>,
    autostart: CheckMenuItem<tauri::Wry>,
}

impl TrayAction {
    fn from_menu_id(id: &str) -> Option<Self> {
        match id {
            SHOW_ID => Some(Self::Show),
            AUTOSTART_ID => Some(Self::ToggleAutostart),
            QUIT_ID => Some(Self::Quit),
            _ => None,
        }
    }
}

/// Builds and retains the desktop tray. Menu callbacks never stop the backend directly.
pub fn install(app: &AppHandle) -> tauri::Result<()> {
    let autostart_enabled = app.autolaunch().is_enabled().unwrap_or(false);
    let show_label = format!("Show {DISPLAY_NAME}");
    let show = MenuItem::with_id(app, SHOW_ID, show_label, true, None::<&str>)?;
    let backend = MenuItem::with_id(app, "backend", "Backend: starting", false, None::<&str>)?;
    let autostart = CheckMenuItem::with_id(
        app,
        AUTOSTART_ID,
        "Launch at login",
        true,
        autostart_enabled,
        None::<&str>,
    )?;
    let quit = MenuItem::with_id(app, QUIT_ID, "Quit", true, None::<&str>)?;
    let menu = Menu::with_items(
        app,
        &[
            &show,
            &backend,
            &autostart,
            &PredefinedMenuItem::separator(app)?,
            &quit,
        ],
    )?;
    let autostart_for_events = autostart.clone();

    TrayIconBuilder::with_id(TRAY_ID)
        // Tauri does not inherit the bundled app icon for programmatic trays.
        .icon(
            app.default_window_icon()
                .cloned()
                .expect("desktop shell bundles a default icon"),
        )
        // Hover text, and the name screen readers and UI automation find the icon by.
        .tooltip(app.package_info().name.clone())
        .menu(&menu)
        .on_menu_event(
            move |app, event| match TrayAction::from_menu_id(event.id().as_ref()) {
                Some(TrayAction::Show) => {
                    let _ = show_main_window(app);
                }
                Some(TrayAction::ToggleAutostart) => {
                    if let Ok(enabled) = toggle_autostart(app) {
                        let _ = autostart_for_events.set_checked(enabled);
                    }
                }
                Some(TrayAction::Quit) => app.exit(0),
                None => {}
            },
        )
        .build(app)?;
    app.manage(TrayControls { backend, autostart });
    Ok(())
}

/// Reflects the supervised backend state in the disabled tray menu item.
///
/// Queued on the main thread instead of called directly: off the main thread, Tauri menu setters wait for the main
/// thread, and on exit the main thread itself waits for the supervisor to stop (which reports `Stopped` through here),
/// so a direct call deadlocked tray → Quit (SPEC-P1.9).
pub fn update_backend_status(app: &AppHandle, status: &BackendStatus) {
    let label = backend_label(status.state);
    let handle = app.clone();
    let _ = app.run_on_main_thread(move || {
        let controls = handle.state::<TrayControls>();
        let _ = controls.backend.set_text(label);
    });
}

/// Returns the current native launch-at-login state.
pub fn autostart_enabled(app: &AppHandle) -> Result<bool, String> {
    app.autolaunch()
        .is_enabled()
        .map_err(|_| "Could not read the launch-at-login setting.".to_string())
}

/// Persists launch-at-login in the current user's native OS setting.
pub fn set_autostart(app: &AppHandle, enabled: bool) -> Result<bool, String> {
    if enabled {
        app.autolaunch()
            .enable()
            .map_err(|_| "Could not enable launch at login.".to_string())?;
    } else {
        app.autolaunch()
            .disable()
            .map_err(|_| "Could not disable launch at login.".to_string())?;
    }
    let enabled = autostart_enabled(app)?;
    let controls = app.state::<TrayControls>();
    let _ = controls.autostart.set_checked(enabled);
    Ok(enabled)
}

fn toggle_autostart(app: &AppHandle) -> Result<bool, String> {
    set_autostart(app, !autostart_enabled(app)?)
}

fn backend_label(state: State) -> &'static str {
    match state {
        State::Starting => "Backend: starting",
        State::Ready => "Backend: ready",
        State::Restarting => "Backend: restarting",
        State::Failed => "Backend: unavailable",
        State::Stopped => "Backend: stopped",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn menu_ids_map_to_expected_actions() {
        assert_eq!(TrayAction::from_menu_id(SHOW_ID), Some(TrayAction::Show));
        assert_eq!(
            TrayAction::from_menu_id(AUTOSTART_ID),
            Some(TrayAction::ToggleAutostart)
        );
        assert_eq!(TrayAction::from_menu_id(QUIT_ID), Some(TrayAction::Quit));
    }

    #[test]
    fn unknown_menu_id_is_ignored() {
        assert_eq!(TrayAction::from_menu_id("other"), None);
    }

    #[test]
    fn backend_labels_cover_each_supervisor_state() {
        assert_eq!(backend_label(State::Starting), "Backend: starting");
        assert_eq!(backend_label(State::Ready), "Backend: ready");
        assert_eq!(backend_label(State::Restarting), "Backend: restarting");
        assert_eq!(backend_label(State::Failed), "Backend: unavailable");
        assert_eq!(backend_label(State::Stopped), "Backend: stopped");
    }
}
