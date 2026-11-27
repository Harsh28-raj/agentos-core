import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Activity, AlertTriangle, Clock, Coins, ExternalLink, Gauge, Loader2, ShieldCheck, Shuffle, Wrench } from 'lucide-react'
import { focusRing } from '../components/common/ui'
import { chatService } from '../services/chatService'
import type { Metrics } from '../types'

const fmtMs = (ms: number | null | undefined) => (ms == null ? '—' : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${ms} ms`)
const fmtNum = (n: number | undefined) => (n ?? 0).toLocaleString()
const shortDay = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString([], { month: 'short', day: 'numeric' })

/** Usage and performance of the caller's assistant (data from GET /system/metrics). */
export default function InsightsPage() {
  const [days, setDays] = useState(7)
  const [data, setData] = useState<Metrics | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    chatService
      .metrics(days)
      .then((m) => !cancelled && (setData(m), setError('')))
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : 'Could not load insights'))
    return () => {
      cancelled = true
    }
  }, [days])

  const t = data?.totals ?? {}

  return (
    <div className="mx-auto h-full max-w-6xl overflow-y-auto pb-6">
      <div className="flex flex-wrap items-end justify-between gap-3 px-1 py-2">
        <div>
          <h1 className="font-display text-2xl font-bold tracking-tight text-fg">Insights</h1>
          <p className="text-sm text-fg-muted">How your assistant has been working: speed, usage and safety.</p>
        </div>
        <div className="flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label="Time range">
          {[7, 30].map((d) => (
            <button
              key={d}
              onClick={() => setDays(d)}
              aria-pressed={days === d}
              className={`rounded-md px-3 py-1.5 text-sm font-semibold transition-colors ${focusRing} ${days === d ? 'bg-accent text-accent-fg' : 'text-fg-muted hover:text-fg'}`}
            >
              Last {d} days
            </button>
          ))}
        </div>
      </div>

      {error && <p role="alert" className="mt-4 rounded-xl border border-danger/30 bg-danger/8 px-4 py-3 text-sm text-fg">{error}</p>}
      {!data && !error && (
        <p className="mt-10 flex items-center justify-center gap-2 text-sm text-fg-muted" role="status">
          <Loader2 size={16} className="animate-spin" aria-hidden="true" /> Loading insights…
        </p>
      )}

      {data && (
        <div className="mt-3 space-y-4">
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat icon={<Activity size={16} />} label="Turns" value={fmtNum(t.turns)} hint={`${fmtNum(t.tool_calls)} tool calls`} />
            <Stat icon={<Clock size={16} />} label="Average response" value={fmtMs(t.avg_latency_ms)} hint="time to final answer" />
            <Stat icon={<Gauge size={16} />} label="Slowest 5%" value={fmtMs(t.p95_latency_ms)} hint="95th percentile" />
            <Stat icon={<Coins size={16} />} label="Model tokens" value={fmtNum(t.tokens)} hint="input + output" />
            <Stat icon={<ShieldCheck size={16} />} label="Approvals asked" value={fmtNum(t.approvals_requested)} hint="paused for your OK" />
            <Stat icon={<Shuffle size={16} />} label="Fallback answers" value={fmtNum(t.fallback_turns)} hint="backup model used" />
            <Stat
              icon={<AlertTriangle size={16} />}
              label="Errors"
              value={fmtNum(t.errors)}
              hint={t.errors ? 'turns that failed' : 'none'}
              tone={t.errors ? 'danger' : undefined}
            />
            <Stat
              icon={<ExternalLink size={16} />}
              label="Tracing"
              value={data.langsmith ? 'LangSmith on' : 'Off'}
              hint={data.langsmith ? 'full traces in LangSmith' : 'set LANGSMITH_TRACING'}
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <section className="rounded-xl border border-line bg-surface p-4 shadow-sm lg:col-span-2">
              <h2 className="font-display text-sm font-bold text-fg">Model tokens per day</h2>
              <p className="text-xs text-fg-muted">Last {days} days · hover a bar for details</p>
              <TokensChart days={data.days} />
            </section>
            <section className="rounded-xl border border-line bg-surface p-4 shadow-sm">
              <h2 className="flex items-center gap-2 font-display text-sm font-bold text-fg">
                <Wrench size={15} className="text-fg-subtle" aria-hidden="true" /> Most used tools
              </h2>
              {data.top_tools.length === 0 ? (
                <p className="mt-3 text-sm text-fg-muted">No tool calls in this period yet.</p>
              ) : (
                <ol className="mt-3 space-y-3">
                  {data.top_tools.map((tool) => (
                    <li key={tool.tool}>
                      <div className="flex justify-between text-sm">
                        <span className="text-fg">{tool.tool.replace(/_/g, ' ')}</span>
                        <span className="font-mono text-fg-muted">{tool.count}</span>
                      </div>
                      <div className="mt-1 h-2 rounded-full bg-subtle" aria-hidden="true">
                        <div className="h-2 rounded-full bg-chart-1" style={{ width: `${(tool.count / data.top_tools[0].count) * 100}%` }} />
                      </div>
                    </li>
                  ))}
                </ol>
              )}
            </section>
          </div>
        </div>
      )}
    </div>
  )
}

function Stat({ icon, label, value, hint, tone }: { icon: ReactNode; label: string; value: string; hint: string; tone?: 'danger' }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-sm">
      <p className="flex items-center gap-2 text-xs font-semibold text-fg-muted">
        <span className={tone === 'danger' ? 'text-danger' : 'text-fg-subtle'} aria-hidden="true">{icon}</span>
        {label}
      </p>
      <p className="mt-2 font-display text-2xl font-bold tracking-tight text-fg">{value}</p>
      <p className="mt-0.5 text-xs text-fg-subtle">{hint}</p>
    </div>
  )
}

/** Single-series column chart: thin bars (≤24px) with a rounded data end, recessive grid,
 *  per-bar hover/focus tooltip and a table view. */
function TokensChart({ days }: { days: Metrics['days'] }) {
  const [hover, setHover] = useState<number | null>(null)
  const [table, setTable] = useState(false)
  const W = 640
  const H = 220
  const pad = { l: 44, r: 8, t: 12, b: 26 }
  const max = Math.max(1, ...days.map((d) => d.tokens))
  const nice = niceMax(max)
  const band = (W - pad.l - pad.r) / days.length
  const barW = Math.min(24, band * 0.6)
  const y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - v / nice)
  const ticks = [0, nice / 2, nice]
  const labelEvery = days.length > 10 ? Math.ceil(days.length / 7) : 1

  if (days.every((d) => d.tokens === 0)) {
    return <p className="mt-6 text-sm text-fg-muted">No activity in this period yet. Chat with the assistant and come back.</p>
  }

  return (
    <div className="relative mt-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={`Model tokens per day, last ${days.length} days`}>
        {ticks.map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} className="stroke-line" strokeWidth="1" />
            <text x={pad.l - 8} y={y(v) + 4} textAnchor="end" className="fill-fg-subtle text-[11px]">
              {compact(v)}
            </text>
          </g>
        ))}
        {days.map((d, i) => {
          const cx = pad.l + band * i + band / 2
          const top = y(d.tokens)
          const base = y(0)
          const h = base - top
          const r = Math.min(4, h / 2, barW / 2)
          return (
            <g
              key={d.date}
              tabIndex={0}
              role="img"
              aria-label={`${shortDay(d.date)}: ${d.tokens.toLocaleString()} tokens, ${d.turns} turns`}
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
                  {shortDay(d.date)}
                </text>
              )}
            </g>
          )
        })}
        <line x1={pad.l} x2={W - pad.r} y1={y(0)} y2={y(0)} className="stroke-line-strong" strokeWidth="1" />
      </svg>

      {hover !== null && (
        <div
          className={`pointer-events-none absolute top-0 z-10 whitespace-nowrap rounded-lg border border-line bg-surface px-3 py-2 text-xs shadow-lg ${
            hover > days.length * 0.7 ? '-translate-x-full' : hover < days.length * 0.3 ? '' : '-translate-x-1/2'
          }`}
          style={{ left: `${((pad.l + band * hover + band / 2) / W) * 100}%` }}
          role="status"
        >
          <p className="font-semibold text-fg">{shortDay(days[hover].date)}</p>
          <p className="text-fg-muted">{days[hover].tokens.toLocaleString()} tokens · {days[hover].turns} turns</p>
          <p className="text-fg-muted">avg response {fmtMs(days[hover].avg_latency_ms)}</p>
        </div>
      )}

      <button onClick={() => setTable((v) => !v)} className={`mt-2 text-xs font-semibold text-accent-text hover:underline ${focusRing}`} aria-expanded={table}>
        {table ? 'Hide table' : 'Show as table'}
      </button>
      {table && (
        <table className="mt-2 w-full text-left text-xs">
          <thead className="text-fg-subtle">
            <tr><th className="py-1 font-semibold">Day</th><th className="font-semibold">Turns</th><th className="font-semibold">Tokens</th><th className="font-semibold">Avg response</th></tr>
          </thead>
          <tbody className="text-fg">
            {days.map((d) => (
              <tr key={d.date} className="border-t border-line">
                <td className="py-1">{shortDay(d.date)}</td><td>{d.turns}</td><td>{d.tokens.toLocaleString()}</td><td>{fmtMs(d.avg_latency_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

function niceMax(v: number) {
  const pow = 10 ** Math.floor(Math.log10(v))
  for (const m of [1, 2, 2.5, 5, 10]) if (m * pow >= v) return m * pow
  return 10 * pow
}

function compact(v: number) {
  return v >= 1_000_000 ? `${(v / 1_000_000).toFixed(1)}M` : v >= 1000 ? `${Math.round(v / 1000)}k` : `${v}`
}
