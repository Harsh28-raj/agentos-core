import { invoke, isTauri } from '@tauri-apps/api/core'
import { listen, type UnlistenFn } from '@tauri-apps/api/event'
import { getCurrentWindow } from '@tauri-apps/api/window'
import { ask, open } from '@tauri-apps/plugin-dialog'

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

/** Native folder picker; `null` when cancelled or outside the desktop shell. */
export async function pickFolder(title: string): Promise<string | null> {
  if (!isTauri()) return null
  const chosen = await open({ directory: true, multiple: false, title })
  return typeof chosen === 'string' ? chosen : null
}

/** Native yes/no question (destructive actions); the browser dialog outside the desktop shell. */
export async function confirmAction(message: string, title: string): Promise<boolean> {
  if (!isTauri()) return window.confirm(message)
  return ask(message, { title, kind: 'warning' })
}

/** Mirrors `updater::UpdateInfo` in Rust (SPEC-P7.1). `version` / `notes` only when `available`. */
export interface UpdateInfo {
  state: 'disabled' | 'upToDate' | 'available'
  current: string
  version?: string
  notes?: string
}

export const UPDATE_AVAILABLE_EVENT = 'update://available'

/** Checks for a newer signed release; `null` outside the desktop shell. */
export async function checkForUpdate(): Promise<UpdateInfo | null> {
  if (!isTauri()) return null
  return invoke<UpdateInfo>('update_check')
}

/** Downloads, verifies and starts the installer; the app closes and restarts. Rejects with the reason on failure. */
export async function installUpdate(): Promise<void> {
  if (!isTauri()) return
  await invoke('update_install')
}

/** Calls `onFound` when the background check finds an update; returns the unsubscribe function. */
export async function onUpdateAvailable(onFound: (info: UpdateInfo) => void): Promise<UnlistenFn> {
  if (!isTauri()) return () => {}
  return listen<UpdateInfo>(UPDATE_AVAILABLE_EVENT, (event) => onFound(event.payload))
}

/** Mirrors `overlay::RadialTarget` in Rust (SPEC-P6.1): the screen to open, and text for the chat composer. */
export interface RadialTarget {
  panel: string
  draft?: string
}

export const RADIAL_WINDOW_LABEL = 'radial'
export const RADIAL_OPEN_EVENT = 'radial://open'

/** True in the radial menu window (its Tauri label), or with `?view=radial` on the browser dev server. */
export function isRadialWindow(): boolean {
  if (isTauri()) return getCurrentWindow().label === RADIAL_WINDOW_LABEL
  return new URLSearchParams(window.location.search).get('view') === RADIAL_WINDOW_LABEL
}

/** Hides the menu, shows the main window and opens `target` there. */
export async function chooseRadial(target: RadialTarget): Promise<void> {
  if (!isTauri()) return
  await invoke('radial_choose', { target })
}

export async function hideRadial(): Promise<void> {
  if (!isTauri()) return
  await invoke('radial_hide')
}

/** Main window: calls `onOpen` when a radial slice was chosen; returns the unsubscribe function. */
export async function onRadialOpen(onOpen: (target: RadialTarget) => void): Promise<UnlistenFn> {
  if (!isTauri()) return () => {}
  return listen<RadialTarget>(RADIAL_OPEN_EVENT, (event) => onOpen(event.payload))
}
