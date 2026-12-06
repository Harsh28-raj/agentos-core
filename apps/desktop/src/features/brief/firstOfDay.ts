/** "Open on the Brief at the first app open of the day" (SPEC-P6.5). The date lives in localStorage: a UI
 *  convenience only, nothing else depends on it. */
export const BRIEF_PANEL_ID = 'brief'
const KEY = 'brief.lastOpened'

const localDay = (now: Date) => now.toLocaleDateString('en-CA') // YYYY-MM-DD in the local timezone

export function isFirstOpenToday(storage: Pick<Storage, 'getItem'> = localStorage, now = new Date()): boolean {
  return storage.getItem(KEY) !== localDay(now)
}

export function markBriefOpened(storage: Pick<Storage, 'setItem'> = localStorage, now = new Date()): void {
  storage.setItem(KEY, localDay(now))
}

/** The shell's first panel: the Brief on the first open of the day (when it exists), else the first panel. */
export function startPanelId(panelIds: readonly string[], firstOpenToday: boolean): string | undefined {
  return firstOpenToday && panelIds.includes(BRIEF_PANEL_ID) ? BRIEF_PANEL_ID : panelIds[0]
}
