//! Tauri commands the UI can call. Thin: each one gathers data and returns it; logic lives elsewhere.
//! TypeScript wrappers live in `src/lib/tauri.ts` (the only place the UI calls `invoke`).

use serde::Serialize;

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
