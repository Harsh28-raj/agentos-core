import { invoke, isTauri } from '@tauri-apps/api/core'

/** The only module that talks to the Rust shell. Every command gets a typed wrapper here, and every wrapper
 *  works outside Tauri (browser dev server, tests) by returning `null`. */

export interface AppInfo {
  version: string
  os: string
}

export async function getAppInfo(): Promise<AppInfo | null> {
  if (!isTauri()) return null
  return invoke<AppInfo>('app_info')
}
