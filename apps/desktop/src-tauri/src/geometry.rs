//! Window placement maths for the radial menu and the orb (SPEC-P6.1, SPEC-P6.2). Pure: physical pixels in, physical
//! pixels out, unit-tested without a window.

/// A monitor's usable area in physical pixels.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Area {
    pub x: i32,
    pub y: i32,
    pub width: u32,
    pub height: u32,
}

impl Area {
    /// The monitor's work area (without the taskbar).
    pub fn of(monitor: &tauri::Monitor) -> Self {
        let work = monitor.work_area();
        Self {
            x: work.position.x,
            y: work.position.y,
            width: work.size.width,
            height: work.size.height,
        }
    }

    pub fn centre(&self) -> (f64, f64) {
        (
            f64::from(self.x) + f64::from(self.width) / 2.0,
            f64::from(self.y) + f64::from(self.height) / 2.0,
        )
    }
}

/// `wanted` moved so that `[start, start + length)` holds `size` pixels; a size larger than the length sits at start.
fn clamp_axis(wanted: i64, size: u32, start: i32, length: u32) -> i32 {
    let last = i64::from(start) + i64::from(length) - i64::from(size);
    wanted.clamp(i64::from(start), last.max(i64::from(start))) as i32
}

/// Moves a `width` × `height` rectangle at (`x`, `y`) the least needed to lie inside `area`.
pub fn keep_inside(x: i32, y: i32, width: u32, height: u32, area: Area) -> (i32, i32) {
    (
        clamp_axis(i64::from(x), width, area.x, area.width),
        clamp_axis(i64::from(y), height, area.y, area.height),
    )
}

/// Top-left corner that centres a `side`-pixel square on `cursor`, kept inside `area`.
pub fn centered_at(cursor: (f64, f64), side: u32, area: Area) -> (i32, i32) {
    let half = f64::from(side) / 2.0;
    keep_inside(
        (cursor.0 - half).round() as i32,
        (cursor.1 - half).round() as i32,
        side,
        side,
        area,
    )
}

/// A `side`-pixel square in the bottom-right corner of `area`, `margin` pixels from both edges.
pub fn corner(area: Area, side: u32, margin: u32) -> (i32, i32) {
    let far = |start: i32, length: u32| i64::from(start) + i64::from(length) - i64::from(side) - i64::from(margin);
    keep_inside(
        far(area.x, area.width) as i32,
        far(area.y, area.height) as i32,
        side,
        side,
        area,
    )
}

/// Where a `width` × `height` panel goes when a `side`-pixel orb at `orb` grows into it: it keeps the orb's edge that
/// is nearer the screen edge and grows toward the screen centre, then is kept inside `area`.
pub fn expanded_origin(orb: (i32, i32), side: u32, width: u32, height: u32, area: Area) -> (i32, i32) {
    let (cx, cy) = area.centre();
    let orb_cx = f64::from(orb.0) + f64::from(side) / 2.0;
    let orb_cy = f64::from(orb.1) + f64::from(side) / 2.0;
    let x = if orb_cx > cx {
        i64::from(orb.0) + i64::from(side) - i64::from(width)
    } else {
        i64::from(orb.0)
    };
    let y = if orb_cy > cy {
        i64::from(orb.1) + i64::from(side) - i64::from(height)
    } else {
        i64::from(orb.1)
    };
    (
        clamp_axis(x, width, area.x, area.width),
        clamp_axis(y, height, area.y, area.height),
    )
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
    fn a_window_larger_than_the_area_sits_at_its_corner() {
        let tiny = Area {
            x: 10,
            y: 20,
            width: 200,
            height: 100,
        };
        assert_eq!(centered_at((100.0, 60.0), 320, tiny), (10, 20));
        assert_eq!(keep_inside(500, 500, 400, 400, tiny), (10, 20));
    }

    #[test]
    fn keep_inside_moves_only_as_much_as_needed() {
        assert_eq!(keep_inside(100, 100, 400, 560, SCREEN), (100, 100));
        assert_eq!(keep_inside(1700, 900, 400, 560, SCREEN), (1520, 480));
        assert_eq!(keep_inside(-50, -10, 400, 560, SCREEN), (0, 0));
    }

    #[test]
    fn corner_is_bottom_right_with_a_margin() {
        assert_eq!(corner(SCREEN, 88, 24), (1808, 928));
    }

    #[test]
    fn expanding_grows_toward_the_screen_centre() {
        // Orb bottom-right: the panel keeps the orb's right and bottom edges.
        assert_eq!(expanded_origin((1808, 928), 88, 400, 560, SCREEN), (1496, 456));
        // Orb top-left: the panel keeps the orb's left and top edges.
        assert_eq!(expanded_origin((24, 24), 88, 400, 560, SCREEN), (24, 24));
        // Orb top-right: the panel grows to the left and down.
        assert_eq!(expanded_origin((1808, 24), 88, 400, 560, SCREEN), (1496, 24));
    }
}
