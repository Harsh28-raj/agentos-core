//! The floating orb and its quick-chat panel (SPEC-P6.2): one transparent always-on-top window that is a small orb
//! while the main window is hidden or minimized, and grows into a compact chat when clicked. Built the first time it
//! is needed. The React side lives in `features/orb/`.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use tauri::{
    AppHandle, Emitter, Manager, Monitor, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder,
};

use crate::geometry::{corner, expanded_origin, keep_inside, Area};

pub const ORB_LABEL: &str = "orb";
/// Sent to the orb window when the shell shrinks it back to the orb (it may have been hidden while expanded).
pub const ORB_COLLAPSED_EVENT: &str = "orb://collapsed";
/// Logical sizes; multiplied by the monitor's scale factor.
const ORB_SIZE: f64 = 88.0;
const PANEL_WIDTH: f64 = 400.0;
const PANEL_HEIGHT: f64 = 560.0;
const MARGIN: f64 = 24.0;

/// Whether the orb is wanted (Settings), whether it is expanded, and where the collapsed orb sits.
pub struct OrbState {
    enabled: AtomicBool,
    expanded: AtomicBool,
    home: Mutex<Option<(i32, i32)>>,
}

impl OrbState {
    pub fn new() -> Self {
        Self {
            enabled: AtomicBool::new(true),
            expanded: AtomicBool::new(false),
            home: Mutex::new(None),
        }
    }

    fn home(&self) -> Option<(i32, i32)> {
        self.home.lock().ok().and_then(|home| *home)
    }

    fn set_home(&self, position: (i32, i32)) {
        if let Ok(mut home) = self.home.lock() {
            *home = Some(position);
        }
    }
}

/// The main window was hidden or minimized: show the orb, if it is enabled.
pub fn on_main_hidden(app: &AppHandle) {
    let state = app.state::<OrbState>();
    if !state.enabled.load(Ordering::Relaxed) {
        return;
    }
    if let Err(error) = show(app, &state) {
        log::warn!("The orb is unavailable: {error}");
    }
}

/// The main window is back: hide the orb, remembering where the user left it.
pub fn on_main_shown(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(ORB_LABEL) {
        remember_position(&window, &app.state::<OrbState>());
        let _ = window.hide();
    }
}

/// Settings → "Floating orb". Turning it off hides the orb at once.
pub fn set_enabled(app: &AppHandle, enabled: bool) {
    app.state::<OrbState>()
        .enabled
        .store(enabled, Ordering::Relaxed);
    if !enabled {
        on_main_shown(app);
    }
}

/// Grows the orb into the quick chat (toward the screen centre, inside the monitor) or shrinks it back.
pub fn expand(app: &AppHandle, expanded: bool) -> Result<(), String> {
    let window = app
        .get_webview_window(ORB_LABEL)
        .ok_or_else(|| "The orb is not open.".to_string())?;
    let state = app.state::<OrbState>();
    if state.expanded.load(Ordering::Relaxed) == expanded {
        return Ok(());
    }
    if !expanded {
        return collapse(app, &window, &state);
    }
    remember_position(&window, &state);
    let orb = state.home().unwrap_or((0, 0));
    let monitor = monitor_of(app, &window).ok_or("No screen found.")?;
    let scale = monitor.scale_factor();
    let (width, height) = (px(PANEL_WIDTH, scale), px(PANEL_HEIGHT, scale));
    let (x, y) = expanded_origin(orb, px(ORB_SIZE, scale), width, height, Area::of(&monitor));
    window
        .set_size(PhysicalSize::new(width, height))
        .map_err(|e| e.to_string())?;
    window
        .set_position(PhysicalPosition::new(x, y))
        .map_err(|e| e.to_string())?;
    state.expanded.store(true, Ordering::Relaxed);
    window.set_focus().map_err(|e| e.to_string())
}

fn show(app: &AppHandle, state: &OrbState) -> Result<(), String> {
    let window = match app.get_webview_window(ORB_LABEL) {
        Some(window) => window,
        None => build(app)?,
    };
    if window.is_visible().map_err(|e| e.to_string())? {
        return Ok(());
    }
    collapse(app, &window, state)?;
    window.show().map_err(|e| e.to_string())
}

fn build(app: &AppHandle) -> Result<WebviewWindow, String> {
    WebviewWindowBuilder::new(app, ORB_LABEL, WebviewUrl::default())
        .title("Orb")
        .inner_size(ORB_SIZE, ORB_SIZE)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .resizable(false)
        .shadow(false)
        .focused(false)
        .visible(false)
        .build()
        .map_err(|e| e.to_string())
}

/// The orb size at its last place (bottom-right of the screen the first time), kept inside that screen.
fn collapse(app: &AppHandle, window: &WebviewWindow, state: &OrbState) -> Result<(), String> {
    let monitor = monitor_of(app, window).ok_or("No screen found.")?;
    let scale = monitor.scale_factor();
    let side = px(ORB_SIZE, scale);
    let area = Area::of(&monitor);
    let (x, y) = match state.home() {
        Some((x, y)) => keep_inside(x, y, side, side, area),
        None => corner(area, side, px(MARGIN, scale)),
    };
    window
        .set_size(PhysicalSize::new(side, side))
        .map_err(|e| e.to_string())?;
    window
        .set_position(PhysicalPosition::new(x, y))
        .map_err(|e| e.to_string())?;
    state.set_home((x, y));
    state.expanded.store(false, Ordering::Relaxed);
    let _ = app.emit_to(ORB_LABEL, ORB_COLLAPSED_EVENT, ());
    Ok(())
}

/// The user may have dragged the collapsed orb: keep its current place as its home.
fn remember_position(window: &WebviewWindow, state: &OrbState) {
    if state.expanded.load(Ordering::Relaxed) || !window.is_visible().unwrap_or(false) {
        return;
    }
    if let Ok(position) = window.outer_position() {
        state.set_home((position.x, position.y));
    }
}

fn monitor_of(app: &AppHandle, window: &WebviewWindow) -> Option<Monitor> {
    window
        .current_monitor()
        .ok()
        .flatten()
        .or_else(|| app.primary_monitor().ok().flatten())
}

fn px(logical: f64, scale: f64) -> u32 {
    (logical * scale).round() as u32
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes_follow_the_scale_factor() {
        assert_eq!(px(ORB_SIZE, 1.0), 88);
        assert_eq!(px(ORB_SIZE, 1.5), 132);
        assert_eq!(px(PANEL_WIDTH, 1.25), 500);
    }

    #[test]
    fn the_orb_starts_enabled_collapsed_and_without_a_home() {
        let state = OrbState::new();
        assert!(state.enabled.load(Ordering::Relaxed));
        assert!(!state.expanded.load(Ordering::Relaxed));
        assert_eq!(state.home(), None);
        state.set_home((10, 20));
        assert_eq!(state.home(), Some((10, 20)));
    }
}
