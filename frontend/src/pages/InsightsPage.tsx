import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Activity, AlertTriangle, Clock, Coins, ExternalLink, Gauge, Loader2, ShieldCheck, Shuffle, Wrench } from 'lucide-react'
import { focusRing } from '../components/common/ui'
import ColumnChart from '../components/insights/ColumnChart'
import { compact } from '../components/insights/format'
import UsageSection from '../components/insights/UsageSection'
import { chatService } from '../services/chatService'
import type { Metrics } from '../types'
import { BRAND } from '../brand'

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
      <div className="px-1 py-2">
        <h1 className="font-display text-2xl font-bold tracking-tight text-fg">Insights</h1>
        <p className="text-sm text-fg-muted">What your AI use costs, and how your assistant has been working.</p>
      </div>

      <div className="mt-2">
        <UsageSection />
      </div>

      <div className="mt-8 flex flex-wrap items-end justify-between gap-3 px-1">
        <div>
          <h2 className="font-display text-lg font-bold tracking-tight text-fg">Assistant activity</h2>
          <p className="text-sm text-fg-muted">Speed, usage and safety of your {BRAND.name} assistant.</p>
        </div>
        <div className="flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label="Activity time range">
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
              <ColumnChart
                ariaLabel={`Model tokens per day, last ${data.days.length} days`}
                formatTick={compact}
                emptyText="No activity in this period yet. Chat with the assistant and come back."
                columns={data.days.map((d) => ({
                  key: d.date,
                  label: shortDay(d.date),
                  value: d.tokens,
                  ariaLabel: `${shortDay(d.date)}: ${d.tokens.toLocaleString()} tokens, ${d.turns} turns`,
                  tooltip: [shortDay(d.date), `${d.tokens.toLocaleString()} tokens · ${d.turns} turns`, `avg response ${fmtMs(d.avg_latency_ms)}`],
                }))}
                table={{
                  headers: ['Day', 'Turns', 'Tokens', 'Avg response'],
                  rows: data.days.map((d) => [shortDay(d.date), d.turns, d.tokens.toLocaleString(), fmtMs(d.avg_latency_ms)]),
                }}
              />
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
