//! Product names used by the shell (D-31). Rename together with `backend/app/core/brand.py`,
//! `packages/shared/src/brand.ts` and `tauri.conf.json` (`productName`, `identifier`).

/// Prefix of the backend's environment variables (`AGENTOS_MODE`, `AGENTOS_SIDECAR`).
pub const ENV_PREFIX: &str = "AGENTOS";
/// The backend CLI on PATH (development, `pip install -e backend`).
pub const CLI_NAME: &str = "agentos";
/// The frozen backend shipped next to the shell executable (P1.4).
pub const SIDECAR_NAME: &str = "agentosd";

/// `MODE` -> `AGENTOS_MODE`.
pub fn env_name(suffix: &str) -> String {
    format!("{ENV_PREFIX}_{suffix}")
}
