/* Local presentation preferences for the desktop startup experience. */
export interface AppearancePreferences {
  splash: boolean
  sound: boolean
}

const KEY = 'agentos.appearance'
export const DEFAULT_APPEARANCE: AppearancePreferences = { splash: true, sound: true }

export function readAppearance(): AppearancePreferences {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    if (!value || typeof value !== 'object') return { ...DEFAULT_APPEARANCE }
    const record = value as Record<string, unknown>
    return {
      splash: typeof record.splash === 'boolean' ? record.splash : true,
      sound: typeof record.sound === 'boolean' ? record.sound : true,
    }
  } catch {
    return { ...DEFAULT_APPEARANCE }
  }
}

export function saveAppearance(value: AppearancePreferences): void {
  try { localStorage.setItem(KEY, JSON.stringify(value)) } catch { /* Storage may be unavailable. */ }
}
