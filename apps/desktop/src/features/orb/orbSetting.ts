import { setOrbEnabled } from '../../lib/tauri'

/** Settings → "Floating orb" (SPEC-P6.2): per device, on unless turned off. The shell keeps no copy across restarts,
 *  so the main window sends it on start (`applyOrbSetting`). */
const KEY = 'orb.enabled'

export function isOrbEnabled(storage: Pick<Storage, 'getItem'> = localStorage): boolean {
  return storage.getItem(KEY) !== 'false'
}

export function saveOrbEnabled(enabled: boolean, storage: Pick<Storage, 'setItem'> = localStorage): void {
  storage.setItem(KEY, String(enabled))
}

/** Sends the stored choice to the shell (main window start-up). */
export function applyOrbSetting(storage: Pick<Storage, 'getItem'> = localStorage): Promise<void> {
  return setOrbEnabled(isOrbEnabled(storage))
}
