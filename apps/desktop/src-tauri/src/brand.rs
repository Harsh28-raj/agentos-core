//! Product names used by the shell (D-31). Rename together with `backend/app/core/brand.py`,
//! `packages/shared/src/brand.ts` and `tauri.conf.json` (`productName`, `identifier`); the full list:
//! `python backend/scripts/brand_places.py` (SPEC-P7.4).

use std::ffi::OsString;

/// Shown to people: menus and error messages.
pub const DISPLAY_NAME: &str = "Orbavel";
/// Prefix of the backend's environment variables (`ORBAVEL_MODE`, `ORBAVEL_SIDECAR`); equal to `brand.ENV_PREFIX` in
/// the backend, which a backend test checks.
pub const ENV_PREFIX: &str = "ORBAVEL";
/// Prefixes from before a rename: variables a user set under the old name keep working. Read, never passed on.
const LEGACY_ENV_PREFIXES: &[&str] = &["AGENTOS"];
/// The backend CLI on PATH (development, `pip install -e backend`).
pub const CLI_NAME: &str = "orbavel";
/// The frozen backend shipped next to the shell executable (P1.4).
pub const SIDECAR_NAME: &str = "orbaveld";

/// `MODE` -> `ORBAVEL_MODE`.
pub fn env_name(suffix: &str) -> String {
    format!("{ENV_PREFIX}_{suffix}")
}

/// The value of a variable the user may have set: the current name first, then the old ones.
pub fn env_value(suffix: &str, lookup: impl Fn(String) -> Option<OsString>) -> Option<OsString> {
    std::iter::once(&ENV_PREFIX)
        .chain(LEGACY_ENV_PREFIXES)
        .find_map(|prefix| lookup(format!("{prefix}_{suffix}")).filter(|value| !value.is_empty()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn env_value_prefers_the_current_name_and_falls_back_to_the_old_one() {
        let old_only = |name: String| (name == "AGENTOS_SIDECAR").then(|| OsString::from("old"));
        assert_eq!(env_value("SIDECAR", old_only), Some(OsString::from("old")));
        let both = |name: String| Some(OsString::from(name));
        assert_eq!(env_value("SIDECAR", both), Some(OsString::from("ORBAVEL_SIDECAR")));
        assert_eq!(env_value("SIDECAR", |_| None), None);
    }

    #[test]
    fn an_empty_variable_counts_as_not_set() {
        assert_eq!(env_value("SIDECAR", |_| Some(OsString::new())), None);
    }
}
