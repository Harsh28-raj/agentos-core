/** Number formatting shared by the web and desktop apps (one source of truth, CODING_RULES §3). */

/** `1234567` → `1.2M`: token counts in tiles and tables. */
export function formatTokens(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)}B`
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`
  return `${n}`
}

/** `12.3456` → `$12.35`; cents below a dollar keep two decimals, large sums drop them. */
export function formatUsd(value: number): string {
  if (value >= 1000) return `$${Math.round(value).toLocaleString('en-US')}`
  return `$${value.toFixed(2)}`
}

/** `1536` → `1.5 KB`: file sizes in search results (1024-based, like the OS file manager). */
export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const units = ['KB', 'MB', 'GB', 'TB']
  let value = bytes / 1024
  let unit = 0
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024
    unit += 1
  }
  return `${value.toFixed(value < 10 ? 1 : 0)} ${units[unit]}`
}

/** `3725` → `1 h 2 min`; under a minute → `< 1 min` (screen time). */
export function formatDuration(seconds: number): string {
  if (seconds < 60) return '< 1 min'
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  return hours ? `${hours} h ${minutes} min` : `${minutes} min`
}
