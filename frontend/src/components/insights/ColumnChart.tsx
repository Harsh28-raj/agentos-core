import { useEffect, useRef, useState } from 'react'
import { focusRing } from 'shared/ui'
import { niceMax } from './format'

export interface Column {
  key: string
  /** Axis label (shown on every n-th column when crowded) */
  label: string
  value: number
  /** Accessible name of the column, e.g. "Nov 27: $12.40, 51 requests" */
  ariaLabel: string
  /** Tooltip lines: the first is the title */
  tooltip: string[]
}

interface Props {
  columns: Column[]
  ariaLabel: string
  formatTick: (v: number) => string
  emptyText: string
  table: { headers: string[]; rows: (string | number)[][] }
}

/** Single-series column chart (dataviz specs): thin bars (≤ 24 px) with a 4 px rounded data end on the baseline,
 *  recessive grid, a per-bar hover / keyboard-focus tooltip with a hit target wider than the mark, and a table view.
 *  One series, so no legend: the card title names it. Colour: the validated `chart-1` token (light + dark). */
export default function ColumnChart({ columns, ariaLabel, formatTick, emptyText, table }: Props) {
  const [hover, setHover] = useState<number | null>(null)
  const tip = hover === null ? undefined : columns[hover]?.tooltip
  const [showTable, setShowTable] = useState(false)
  // Draw at the container's real width so 11 px labels stay 11 px on a phone (a fixed viewBox shrinks them)
  const box = useRef<HTMLDivElement>(null)
  const [W, setW] = useState(640)
  const hasData = columns.some((c) => c.value > 0)
  useEffect(() => {
    const el = box.current
    if (!el) return
    const update = () => setW(Math.max(260, Math.round(el.clientWidth)))
    update()
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => ro.disconnect()
  }, [hasData]) // the chart element exists only once there is data to draw
  const H = 220
  const pad = { l: 48, r: 8, t: 12, b: 26 }
  const max = Math.max(0, ...columns.map((c) => c.value))
  const nice = niceMax(max || 1)
  const band = (W - pad.l - pad.r) / Math.max(columns.length, 1)
  const barW = Math.min(24, band * 0.6)
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice)
  const ticks = [0, nice / 2, nice]
  // About one "Nov 27" label per 56 px, and at most 7 across
  const maxLabels = Math.max(2, Math.min(7, Math.floor((W - pad.l - pad.r) / 56)))
  const labelEvery = columns.length > maxLabels ? Math.ceil(columns.length / maxLabels) : 1

  if (columns.length === 0 || max === 0) {
    return <p className="mt-6 text-sm text-fg-muted">{emptyText}</p>
  }

  return (
    <div ref={box} className="relative mt-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={ariaLabel}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} className="stroke-line" strokeWidth="1" />
            <text x={pad.l - 8} y={y(v) + 4} textAnchor="end" className="fill-fg-subtle text-[11px]">
              {formatTick(v)}
            </text>
          </g>
        ))}
        {columns.map((c, i) => {
          const cx = pad.l + band * i + band / 2
          const top = y(c.value)
          const base = y(0)
          const h = base - top
          const r = Math.min(4, h / 2, barW / 2)
          return (
            <g
              key={c.key}
              tabIndex={0}
              role="img"
              aria-label={c.ariaLabel}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              className="outline-none"
            >
              {/* Hit target: the whole column, bigger than the mark */}
              <rect x={cx - band / 2} y={pad.t} width={band} height={H - pad.t - pad.b} fill="transparent" />
              {h > 0 && (
                <path
                  d={`M${cx - barW / 2},${base} V${top + r} Q${cx - barW / 2},${top} ${cx - barW / 2 + r},${top} H${cx + barW / 2 - r} Q${cx + barW / 2},${top} ${cx + barW / 2},${top + r} V${base} Z`}
                  className={`fill-chart-1 transition-opacity ${hover !== null && hover !== i ? 'opacity-50' : ''}`}
                />
              )}
              {i % labelEvery === 0 && (
                <text x={cx} y={H - 8} textAnchor="middle" className="fill-fg-subtle text-[11px]">
                  {c.label}
                </text>
              )}
            </g>
          )
        })}
        <line x1={pad.l} x2={W - pad.r} y1={y(0)} y2={y(0)} className="stroke-line-strong" strokeWidth="1" />
      </svg>

      {hover !== null && tip && (
        <div
          className={`pointer-events-none absolute top-0 z-10 whitespace-nowrap rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg ${
            hover > columns.length * 0.7 ? '-translate-x-full' : hover < columns.length * 0.3 ? '' : '-translate-x-1/2'
          }`}
          style={{ left: `${((pad.l + band * hover + band / 2) / W) * 100}%` }}
          role="status"
        >
          {tip.map((line, j) => (
            <p key={j} className={j === 0 ? 'font-semibold text-fg' : 'text-fg-muted'}>
              {line}
            </p>
          ))}
        </div>
      )}

      <button
        onClick={() => setShowTable((v) => !v)}
        className={`mt-2 text-xs font-semibold text-accent-text hover:underline ${focusRing}`}
        aria-expanded={showTable}
      >
        {showTable ? 'Hide table' : 'Show as table'}
      </button>
      {showTable && (
        <table className="mt-2 w-full text-left text-xs">
          <thead className="text-fg-subtle">
            <tr>
              {table.headers.map((h, j) => (
                <th key={h} className={`font-semibold ${j === 0 ? 'py-1' : ''}`}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="text-fg">
            {table.rows.map((row) => (
              <tr key={String(row[0])} className="border-t border-line">
                {row.map((cell, j) => (
                  <td key={j} className={j === 0 ? 'py-1' : ''}>
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
