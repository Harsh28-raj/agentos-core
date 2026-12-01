import { invoke, isTauri } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'

/** The only module that talks to the Rust shell. Every command gets a typed wrapper here, and every wrapper
 *  works outside Tauri (browser dev server, tests) by returning `null` / doing nothing. */

export interface AppInfo {
  version: string
  os: string
}

export async function getAppInfo(): Promise<AppInfo | null> {
  if (!isTauri()) return null
  return invoke<AppInfo>('app_info')
}

/** Mirrors `sidecar::BackendStatus` in Rust (SPEC-P1.3). `baseUrl` and `token` are set only when `ready`. */
export type BackendState = 'starting' | 'ready' | 'restarting' | 'failed' | 'stopped'

export interface BackendStatus {
  state: BackendState
  baseUrl?: string
  token?: string
  attempt?: number
  reason?: string
  stderrTail?: string
}

export const BACKEND_STATUS_EVENT = 'backend://status'

export async function getBackendStatus(): Promise<BackendStatus | null> {
  if (!isTauri()) return null
  return invoke<BackendStatus>('backend_status')
}

export async function restartBackend(): Promise<void> {
  if (!isTauri()) return
  await invoke('restart_backend')
}

/** Calls `onChange` on every backend state change; returns the unsubscribe function. */
export async function onBackendStatus(onChange: (status: BackendStatus) => void): Promise<UnlistenFn> {
  if (!isTauri()) return () => {}
  return listen<BackendStatus>(BACKEND_STATUS_EVENT, (event) => onChange(event.payload))
}
