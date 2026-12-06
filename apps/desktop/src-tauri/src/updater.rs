//! Auto-update (SPEC-P7.1, D-51): Tauri's updater plugin, only in builds that carry the owner's public key.
//!
//! The plugin verifies the minisign signature (and, with `requireSignedVersion`, the signed version) before install.
//! This module decides whether the plugin runs at all, checks in the background, and installs on request after
//! stopping the backend: the plugin's own exit hook does not run our `RunEvent::Exit` handler.

use std::sync::Mutex;
use std::time::Duration;

use serde::Serialize;
use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager, Runtime};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::sidecar::Supervisor;

/// Event the UI listens to when the background check finds a release.
pub const UPDATE_AVAILABLE_EVENT: &str = "update://available";
const FIRST_CHECK_AFTER: Duration = Duration::from_secs(60);
const CHECK_EVERY: Duration = Duration::from_secs(6 * 60 * 60);

/// True only for a non-empty `pubkey` and at least one endpoint in `plugins.updater`. The repository's configs carry
/// neither, so dev builds never update; the plugin itself refuses to start without a key.
pub fn is_configured(plugin_config: Option<&Value>) -> bool {
    let Some(config) = plugin_config else { return false };
    let has_key = config.get("pubkey").and_then(Value::as_str).is_some_and(|key| !key.trim().is_empty());
    let has_endpoint = config.get("endpoints").and_then(Value::as_array).is_some_and(|list| !list.is_empty());
    has_key && has_endpoint
}

#[derive(Debug, Clone, Copy, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub enum UpdateState {
    Disabled,
    UpToDate,
    Available,
}

/// What Settings shows. `version` / `notes` only when an update is available.
#[derive(Debug, Clone, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase")]
pub struct UpdateInfo {
    pub state: UpdateState,
    pub current: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub version: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub notes: Option<String>,
}

impl UpdateInfo {
    pub fn plain(state: UpdateState) -> Self {
        Self { state, current: env!("CARGO_PKG_VERSION").to_string(), version: None, notes: None }
    }

    fn available(update: &Update) -> Self {
        Self {
            state: UpdateState::Available,
            current: update.current_version.clone(),
            version: Some(update.version.clone()),
            notes: update.body.clone().filter(|notes| !notes.trim().is_empty()),
        }
    }
}

/// Managed state: whether the plugin runs in this build, and the last update found.
pub struct Updates {
    enabled: bool,
    pending: Mutex<Option<Update>>,
}

impl Updates {
    pub fn new(enabled: bool) -> Self {
        Self { enabled, pending: Mutex::new(None) }
    }
}

/// Checks now; remembers what it found.
pub async fn check<R: Runtime>(app: &AppHandle<R>) -> Result<UpdateInfo, String> {
    let updates = app.state::<Updates>();
    if !updates.enabled {
        return Ok(UpdateInfo::plain(UpdateState::Disabled));
    }
    let found = app.updater().map_err(|e| e.to_string())?.check().await.map_err(|e| e.to_string())?;
    let info = found.as_ref().map_or_else(|| UpdateInfo::plain(UpdateState::UpToDate), UpdateInfo::available);
    if let Ok(mut slot) = updates.pending.lock() {
        *slot = found;
    }
    Ok(info)
}

/// Downloads and verifies the pending update (checking again if none), stops the backend, then starts the installer;
/// on Windows the process exits there. Any error leaves the app and the backend running.
pub async fn install<R: Runtime>(app: &AppHandle<R>) -> Result<(), String> {
    let pending = app.state::<Updates>().pending.lock().ok().and_then(|slot| slot.clone());
    let update = match pending {
        Some(update) => update,
        None => {
            check(app).await?;
            app.state::<Updates>()
                .pending
                .lock()
                .ok()
                .and_then(|slot| slot.clone())
                .ok_or_else(|| "No update is available.".to_string())?
        }
    };
    if update.download_url.scheme() != "https" {
        return Err("Refusing an update that is not downloaded over HTTPS.".to_string());
    }
    let bytes = update.download(|_, _| {}, || {}).await.map_err(|e| e.to_string())?; // verifies the signature
    let supervisor = app.state::<Supervisor>().inner().clone();
    supervisor.stop().await;
    if let Err(error) = update.install(bytes) {
        supervisor.start().await; // the installer did not start: keep working
        return Err(error.to_string());
    }
    Ok(())
}

/// Background check: once shortly after start, then every few hours. Announces a found update to the UI.
pub fn spawn_background_checks<R: Runtime>(app: AppHandle<R>) {
    tauri::async_runtime::spawn(async move {
        tokio::time::sleep(FIRST_CHECK_AFTER).await;
        loop {
            match check(&app).await {
                Ok(info) if info.state == UpdateState::Available => {
                    let _ = app.emit(UPDATE_AVAILABLE_EVENT, &info);
                }
                Ok(_) => {}
                Err(error) => log::warn!("Update check failed: {error}"),
            }
            tokio::time::sleep(CHECK_EVERY).await;
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn configured_only_with_a_key_and_an_endpoint() {
        let endpoint = "https://example.invalid/latest.json";
        assert!(!is_configured(None));
        assert!(!is_configured(Some(&json!({}))));
        assert!(!is_configured(Some(&json!({ "pubkey": "", "endpoints": [endpoint] }))));
        assert!(!is_configured(Some(&json!({ "pubkey": "   ", "endpoints": [endpoint] }))));
        assert!(!is_configured(Some(&json!({ "pubkey": "dW50cnVzdGVk", "endpoints": [] }))));
        assert!(is_configured(Some(&json!({ "pubkey": "dW50cnVzdGVk", "endpoints": [endpoint] }))));
    }

    #[test]
    fn update_info_is_camel_case_without_empty_fields() {
        let value = serde_json::to_value(UpdateInfo::plain(UpdateState::UpToDate)).expect("serialises");
        assert_eq!(value, json!({ "state": "upToDate", "current": env!("CARGO_PKG_VERSION") }));
        let info = UpdateInfo {
            state: UpdateState::Available,
            current: "0.1.0".into(),
            version: Some("0.2.0".into()),
            notes: Some("Fixes".into()),
        };
        let value = serde_json::to_value(info).expect("serialises");
        assert_eq!(value["state"], "available");
        assert_eq!(value["version"], "0.2.0");
    }

    #[test]
    fn the_repository_config_cannot_update() {
        let conf: Value = serde_json::from_str(include_str!("../tauri.conf.json")).expect("valid json");
        assert!(!is_configured(conf.pointer("/plugins/updater")));
    }
}
