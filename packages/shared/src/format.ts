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
