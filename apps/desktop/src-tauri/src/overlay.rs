//! The radial menu window (SPEC-P6.1): a small transparent window centred on the pointer, opened by the global
//! shortcut. Created on the first press, then only hidden and shown. The React side lives in `features/radial/`.

use serde::{Deserialize, Serialize};
use tauri::{
    AppHandle, Emitter, Manager, PhysicalPosition, PhysicalSize, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder,
};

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

/// A monitor's usable area in physical pixels.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Area {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

impl Area {
    fn centre(&self) -> (f64, f64) {
        (
            f64::from(self.x) + f64::from(self.width) / 2.0,
            f64::from(self.y) + f64::from(self.height) / 2.0,
        )
    }
}

/// Top-left corner that centres a `side`-pixel square on `cursor`, kept inside `area` (pure, unit-tested).
pub fn centered_at(cursor: (f64, f64), side: u32, area: Area) -> (i32, i32) {
    let axis = |c: f64, start: i32, length: u32| -> i32 {
        let wanted = (c - f64::from(side) / 2.0).round() as i64;
        let last = i64::from(start) + i64::from(length) - i64::from(side);
        wanted.clamp(i64::from(start), last.max(i64::from(start))) as i32
    };
    (
        axis(cursor.0, area.x, area.width),
        axis(cursor.1, area.y, area.height),
    )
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
    let work = monitor.work_area();
    let area = Area {
        x: work.position.x,
        y: work.position.y,
        width: work.size.width,
        height: work.size.height,
    };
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

    const SCREEN: Area = Area {
        x: 0,
        y: 0,
        width: 1920,
        height: 1040,
    };

    #[test]
    fn centres_on_the_cursor() {
        assert_eq!(centered_at((960.0, 520.0), 320, SCREEN), (800, 360));
    }

    #[test]
    fn stays_inside_every_edge() {
        assert_eq!(centered_at((5.0, 5.0), 320, SCREEN), (0, 0));
        assert_eq!(centered_at((1915.0, 1035.0), 320, SCREEN), (1600, 720));
    }

    #[test]
    fn respects_a_monitor_with_an_offset() {
        let left = Area {
            x: -1280,
            y: 200,
            width: 1280,
            height: 1024,
        };
        assert_eq!(centered_at((-1275.0, 210.0), 320, left), (-1280, 200));
        assert_eq!(centered_at((-640.0, 712.0), 320, left), (-800, 552));
    }

    #[test]
    fn a_window_larger_than_the_monitor_sits_at_its_corner() {
        let tiny = Area {
            x: 10,
            y: 20,
            width: 200,
            height: 100,
        };
        assert_eq!(centered_at((100.0, 60.0), 320, tiny), (10, 20));
    }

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
