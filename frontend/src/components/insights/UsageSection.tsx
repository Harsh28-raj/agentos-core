import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { CircleCheck, Info, Loader2, OctagonAlert, PiggyBank, Receipt, TrendingUp, TriangleAlert, Wallet } from 'lucide-react'
import { focusRing } from '../common/ui'
import { chatService } from '../../services/chatService'
import type { UsageGroup, UsagePeriod, UsageSummary } from '../../types'
import ColumnChart from './ColumnChart'
import WasteCard from './WasteCard'
import { fmtUsd } from './format'
import { BRAND } from '../../brand'

const PERIODS: { id: UsagePeriod; label: string }[] = [
  { id: 'day', label: 'Today' },
  { id: 'week', label: 'This week' },
  { id: 'month', label: 'This month' },
]
const GROUPS: { id: Exclude<UsageGroup, 'day'>; label: string }[] = [
  { id: 'source', label: 'Source' },
  { id: 'model', label: 'Model' },
  { id: 'project', label: 'Project' },
]

const fmtTokens = (n: number) =>
  n >= 1e9 ? `${(n / 1e9).toFixed(1)}B` : n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1e3 ? `${(n / 1e3).toFixed(1)}K` : `${n}`
const shortDay = (iso: string) => new Date(iso + 'T00:00:00').toLocaleDateString([], { month: 'short', day: 'numeric' })
const tickUsd = (v: number) => (v >= 1000 ? `$${(v / 1000).toFixed(v >= 10_000 ? 0 : 1)}k` : v >= 10 || v === 0 ? `$${Math.round(v)}` : `$${v.toFixed(2)}`)

/** AI spending from GET /usage/summary: AgentOS turns, plus Claude Code in desktop mode (vision §6.2). */
export default function UsageSection() {
  const [period, setPeriod] = useState<UsagePeriod>('week')
  const [by, setBy] = useState<Exclude<UsageGroup, 'day'>>('source')
  const [summary, setSummary] = useState<UsageSummary | null>(null)
  const [daily, setDaily] = useState<UsageSummary | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let cancelled = false
    const requests: Promise<UsageSummary | null>[] = [
      chatService.usageSummary(period, by),
      period === 'day' ? Promise.resolve(null) : chatService.usageSummary(period, 'day'),
    ]
    Promise.all(requests)
      .then(([s, d]) => {
        if (cancelled) return
        setSummary(s)
        setDaily(d)
        setError('')
      })
      .catch((e) => !cancelled && setError(e instanceof Error ? e.message : 'Could not load AI usage'))
    return () => {
      cancelled = true
    }
  }, [period, by])

  const t = summary?.totals
  const periodWord = period === 'day' ? 'today' : period === 'week' ? 'this week' : 'this month'

  return (
    <section aria-labelledby="ai-spending" className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3 px-1">
        <div>
          <h2 id="ai-spending" className="font-display text-lg font-bold tracking-tight text-fg">AI spending</h2>
          <p className="text-sm text-fg-muted">
            What your AI use would cost at API list prices{summary?.claude_code ? `: ${BRAND.name} and Claude Code` : ''}.
          </p>
        </div>
        <Segmented label="Spending period" options={PERIODS} value={period} onChange={setPeriod} />
      </div>

      {error && <p role="alert" className="rounded-xl border border-danger/30 bg-danger/8 px-4 py-3 text-sm text-fg">{error}</p>}
      {!summary && !error && (
        <p className="flex items-center justify-center gap-2 py-6 text-sm text-fg-muted" role="status">
          <Loader2 size={16} className="animate-spin" aria-hidden="true" /> Loading AI usage…
        </p>
      )}

      {summary && t && (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Tile icon={<Wallet size={16} />} label="Spend" value={fmtUsd(t.cost_usd)} hint={`API-equivalent, ${periodWord}`} />
            <Tile
              icon={<Receipt size={16} />}
              label="Requests"
              value={t.requests.toLocaleString()}
              hint={`${fmtTokens(t.input_tokens)} in · ${fmtTokens(t.output_tokens)} out`}
            />
            <Tile icon={<PiggyBank size={16} />} label="Saved by caching" value={fmtUsd(t.cache_savings_usd)} hint="vs. paying full input price" />
            <Tile
              icon={<TrendingUp size={16} />}
              label="Forecast"
              value={period === 'day' || summary.forecast_cost_usd == null ? '—' : fmtUsd(summary.forecast_cost_usd)}
              hint={period === 'day' ? 'shown for week and month' : summary.forecast_cost_usd == null ? 'too early in the period' : `by the end of ${period === 'week' ? 'the week' : 'the month'}`}
            />
          </div>

          {summary.budget && <BudgetMeter budget={summary.budget} period={period} />}

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="rounded-xl border border-line bg-surface p-4 shadow-sm lg:col-span-2">
              <h3 className="font-display text-sm font-bold text-fg">Spend per day</h3>
              {period === 'day' || !daily ? (
                <p className="mt-6 text-sm text-fg-muted">Pick "This week" or "This month" to see spending day by day.</p>
              ) : (
                <>
                  <p className="text-xs text-fg-muted">API-equivalent USD · hover a bar for details</p>
                  <ColumnChart
                    ariaLabel={`AI spend per day, ${periodWord}`}
                    formatTick={tickUsd}
                    emptyText={`No AI usage recorded ${periodWord} yet.`}
                    columns={daily.breakdown.map((d) => ({
                      key: d.key,
                      label: shortDay(d.key),
                      value: d.cost_usd,
                      ariaLabel: `${shortDay(d.key)}: ${fmtUsd(d.cost_usd)}, ${d.requests} requests`,
                      tooltip: [shortDay(d.key), `${fmtUsd(d.cost_usd)} · ${d.requests.toLocaleString()} requests`,
                        `${fmtTokens(d.input_tokens)} in · ${fmtTokens(d.output_tokens)} out`],
                    }))}
                    table={{
                      headers: ['Day', 'Spend', 'Requests', 'Input', 'Output'],
                      rows: daily.breakdown.map((d) => [shortDay(d.key), fmtUsd(d.cost_usd), d.requests,
                        fmtTokens(d.input_tokens), fmtTokens(d.output_tokens)]),
                    }}
                  />
                </>
              )}
            </div>

            <div className="rounded-xl border border-line bg-surface p-4 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-display text-sm font-bold text-fg">Where it goes</h3>
                <Segmented label="Break spending down by" options={GROUPS} value={by} onChange={setBy} small />
              </div>
              <Breakdown rows={summary.breakdown} />
            </div>
          </div>

          <WasteCard period={period} />

          <Notes summary={summary} />
        </>
      )}
    </section>
  )
}

function Segmented<T extends string>({ label, options, value, onChange, small }: {
  label: string
  options: { id: T; label: string }[]
  value: T
  onChange: (v: T) => void
  small?: boolean
}) {
  return (
    <div className="flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.id}
          onClick={() => onChange(o.id)}
          aria-pressed={value === o.id}
          className={`rounded-md font-semibold transition-colors ${small ? 'px-2 py-1 text-xs' : 'px-3 py-1.5 text-sm'} ${focusRing} ${
            value === o.id ? 'bg-accent text-accent-fg' : 'text-fg-muted hover:text-fg'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

function Tile({ icon, label, value, hint }: { icon: ReactNode; label: string; value: string; hint: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-sm">
      <p className="flex items-center gap-2 text-xs font-semibold text-fg-muted">
        <span className="text-fg-subtle" aria-hidden="true">{icon}</span>
        {label}
      </p>
      <p className="mt-2 font-display text-2xl font-bold tracking-tight text-fg">{value}</p>
      <p className="mt-0.5 text-xs text-fg-subtle">{hint}</p>
    </div>
  )
}

/** Meter (dataviz): the fill carries severity (accent → warning → danger), the track is a lighter step of the same
 *  colour, and the state is also given as an icon + text, never by colour alone. */
function BudgetMeter({ budget, period }: { budget: NonNullable<UsageSummary['budget']>; period: UsagePeriod }) {
  const tone = {
    ok: { fill: 'bg-accent', track: 'bg-accent/15', icon: <CircleCheck size={16} className="text-accent-text" />, text: 'Within budget' },
    warning: { fill: 'bg-warning', track: 'bg-warning/15', icon: <TriangleAlert size={16} className="text-warning" />, text: 'Over 80% of budget' },
    over: { fill: 'bg-danger', track: 'bg-danger/15', icon: <OctagonAlert size={16} className="text-danger" />, text: 'Over budget' },
  }[budget.status]
  const willGoOver = budget.status !== 'over' && budget.forecast_status === 'over'
  const width = Math.min(budget.percent, 100)
  return (
    <div className="rounded-xl border border-line bg-surface p-4 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p className="flex items-center gap-2 font-semibold text-fg">
          <span aria-hidden="true">{tone.icon}</span>
          {tone.text}
          {willGoOver && <span className="font-normal text-fg-muted">· on track to go over</span>}
        </p>
        <p className="font-mono text-fg-muted">
          {fmtUsd(budget.spent_usd)} of {fmtUsd(budget.limit_usd)} {period === 'week' ? 'weekly' : 'monthly'} budget ({Math.round(budget.percent)}%)
        </p>
      </div>
      <div
        className={`relative mt-3 h-2 rounded-full ${tone.track}`}
        role="meter"
        aria-label={`Budget used: ${Math.round(budget.percent)}%`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(width)}
      >
        <div className={`h-2 rounded-full ${tone.fill}`} style={{ width: `${width}%` }} />
        {/* 80% warning threshold */}
        <div className="absolute -top-1 h-4 w-0.5 rounded bg-fg-muted ring-1 ring-surface" style={{ left: '80%' }} title="80% warning level" aria-hidden="true" />
      </div>
    </div>
  )
}

/** Ranked horizontal bars: one series (chart-1), names and values in text tokens, sorted by spend. */
function Breakdown({ rows }: { rows: UsageSummary['breakdown'] }) {
  if (rows.length === 0) return <p className="mt-3 text-sm text-fg-muted">Nothing recorded in this period yet.</p>
  const byCost = rows.some((r) => r.cost_usd > 0)
  const max = Math.max(...rows.map((r) => (byCost ? r.cost_usd : r.requests)), 1e-9)
  const shown = rows.slice(0, 8)
  const rest = rows.slice(8)
  return (
    <ol className="mt-3 space-y-3">
      {shown.map((r) => {
        const v = byCost ? r.cost_usd : r.requests
        return (
          <li key={r.key}>
            <div className="flex justify-between gap-3 text-sm">
              <span className="truncate text-fg" title={r.key}>{r.key}</span>
              <span className="shrink-0 font-mono text-fg-muted">
                {byCost ? fmtUsd(r.cost_usd) : `${r.requests.toLocaleString()} req`}
              </span>
            </div>
            <div className="mt-1 h-2 rounded-full bg-subtle" aria-hidden="true">
              <div className="h-2 rounded-full bg-chart-1" style={{ width: `${Math.max((v / max) * 100, v > 0 ? 2 : 0)}%` }} />
            </div>
            <p className="mt-0.5 text-xs text-fg-subtle">
              {r.requests.toLocaleString()} requests · {fmtTokens(r.input_tokens + r.output_tokens)} tokens
            </p>
          </li>
        )
      })}
      {rest.length > 0 && (
        <li className="text-xs text-fg-muted">
          + {rest.length} more ({fmtUsd(rest.reduce((s, r) => s + r.cost_usd, 0))})
        </li>
      )}
    </ol>
  )
}

function Notes({ summary }: { summary: UsageSummary }) {
  const t = summary.totals
  const notes: string[] = ['Costs are API list prices. Free tiers and subscriptions don’t charge these amounts, but they show the real value of what you used.']
  if (t && t.unpriced_requests > 0) {
    notes.push(`${t.unpriced_requests.toLocaleString()} requests used models without a known price and are left out of the cost.`)
  }
  if (!summary.claude_code) {
    notes.push(`Claude Code usage is read from your own computer, so it appears only when ${BRAND.name} runs in desktop mode.`)
  }
  return (
    <div className="flex gap-2 rounded-xl border border-line bg-subtle/60 px-4 py-3 text-xs text-fg-muted">
      <Info size={14} className="mt-0.5 shrink-0 text-fg-subtle" aria-hidden="true" />
      <ul className="space-y-1">
        {notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </div>
  )
}
