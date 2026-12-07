//! The radial menu window (SPEC-P6.1): a small transparent window centred on the pointer, opened by the global
//! shortcut. Created on the first press, then only hidden and shown. The React side lives in `features/radial/`.

use serde::{Deserialize, Serialize};
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder,
};

use crate::geometry::{centered_at, Area};
use crate::shortcut;

pub const RADIAL_LABEL: &str = "radial";
/// Event the main window listens to: open a panel (and maybe fill the chat composer).
pub const RADIAL_OPEN_EVENT: &str = "radial://open";
/// Side of the square window in logical pixels (the ring is drawn inside it).
const RADIAL_SIZE: f64 = 320.0;
const MAX_PANEL_ID: usize = 40;
const MAX_DRAFT: usize = 200;

/// What a slice asks the main window to do. Validated before it is forwarded.
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct RadialTarget {
    pub panel: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub draft: Option<String>,
}

impl RadialTarget {
    pub fn validate(&self) -> Result<(), String> {
        let id_ok = !self.panel.is_empty()
            && self.panel.len() <= MAX_PANEL_ID
            && self
                .panel
                .bytes()
                .all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || b == b'-');
        if !id_ok {
            return Err("Unknown screen.".into());
        }
        if self
            .draft
            .as_ref()
            .is_some_and(|d| d.chars().count() > MAX_DRAFT)
        {
            return Err("The chat text is too long.".into());
        }
        Ok(())
    }
}

/// Shortcut handler: shows the menu at the pointer, or hides it when it is already open. If the menu can't be
/// shown, the main window is toggled instead so the shortcut never does nothing.
pub fn toggle_radial(app: &AppHandle) {
    if let Err(error) = try_toggle(app) {
        log::warn!("Radial menu unavailable, toggling the main window: {error}");
        let _ = shortcut::toggle_main_window(app);
    }
}

fn try_toggle(app: &AppHandle) -> Result<(), String> {
    let window = match app.get_webview_window(RADIAL_LABEL) {
        Some(window) => window,
        None => build(app)?,
    };
    if window.is_visible().map_err(|e| e.to_string())? {
        return window.hide().map_err(|e| e.to_string());
    }
    place(app, &window)?;
    window.show().map_err(|e| e.to_string())?;
    window.set_focus().map_err(|e| e.to_string())
}

fn build(app: &AppHandle) -> Result<WebviewWindow, String> {
    WebviewWindowBuilder::new(app, RADIAL_LABEL, WebviewUrl::default())
        .title("Radial menu")
        .inner_size(RADIAL_SIZE, RADIAL_SIZE)
        .decorations(false)
        .transparent(true)
        .always_on_top(true)
        .skip_taskbar(true)
        .resizable(false)
        .shadow(false)
        .visible(false)
        .build()
        .map_err(|e| e.to_string())
}

/// Sizes the window for the pointer's monitor (DPI) and centres it on the pointer inside that monitor.
fn place(app: &AppHandle, window: &WebviewWindow) -> Result<(), String> {
    let cursor = app.cursor_position().ok();
    let monitor = cursor
        .and_then(|c| app.monitor_from_point(c.x, c.y).ok().flatten())
        .or_else(|| app.primary_monitor().ok().flatten());
    let Some(monitor) = monitor else {
        return window.center().map_err(|e| e.to_string());
    };
    let area = Area::of(&monitor);
    let side = (RADIAL_SIZE * monitor.scale_factor()).round() as u32;
    let (x, y) = centered_at(cursor.map_or(area.centre(), |c| (c.x, c.y)), side, area);
    window
        .set_position(PhysicalPosition::new(x, y))
        .map_err(|e| e.to_string())?;
    window
        .set_size(PhysicalSize::new(side, side))
        .map_err(|e| e.to_string())
}

/// Hides the menu if it exists.
pub fn hide_radial(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(RADIAL_LABEL) {
        let _ = window.hide();
    }
}

/// A slice was chosen: hide the menu, bring the main window forward and tell it what to open.
pub fn choose(app: &AppHandle, target: &RadialTarget) -> Result<(), String> {
    target.validate()?;
    hide_radial(app);
    shortcut::show_main_window(app)?;
    app.emit_to("main", RADIAL_OPEN_EVENT, target)
        .map_err(|_| "Could not open that screen.".to_string())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn target(panel: &str, draft: Option<&str>) -> RadialTarget {
        RadialTarget {
            panel: panel.into(),
            draft: draft.map(Into::into),
        }
    }

    #[test]
    fn targets_are_validated() {
        assert!(target("chat", Some("Using Notes: ")).validate().is_ok());
        assert!(target("app-usage", None).validate().is_ok());
        for bad in ["", "Chat", "../x", "a b", &"x".repeat(41)] {
            assert!(target(bad, None).validate().is_err(), "{bad:?}");
        }
        assert!(target("chat", Some(&"é".repeat(200))).validate().is_ok());
        assert!(target("chat", Some(&"x".repeat(201))).validate().is_err());
    }
}
