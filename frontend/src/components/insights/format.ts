/** Number formatting shared by the Insights charts. */
export function niceMax(v: number) {
  const pow = 10 ** Math.floor(Math.log10(v))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= v) return m * pow
  return 10 * pow
}

export function compact(v: number) {
  return v >= 1_000_000 ? `${(v / 1_000_000).toFixed(1)}M` : v >= 1000 ? `${Math.round(v / 1000)}k` : `${v}`
}

export function fmtUsd(v: number | null | undefined) {
  if (v == null) return '—'
  if (v > 0 && v < 0.01) return '<$0.01'
  return `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}
