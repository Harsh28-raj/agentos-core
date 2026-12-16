import type { UsageGroup, UsagePeriod, UsageSummary, WasteSummary } from 'api-client'
import { useState } from 'react'
import { formatTokens, formatUsd } from 'shared/format'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { Choice } from './Choice'
import { useUsageSummary, useUsageWaste } from './queries'

const PERIODS = [
  { id: 'day', label: 'Today' },
  { id: 'week', label: 'This week' },
  { id: 'month', label: 'This month' },
] as const satisfies readonly { id: UsagePeriod; label: string }[]

const GROUPS = [
  { id: 'source', label: 'Source' },
  { id: 'model', label: 'Model' },
  { id: 'project', label: 'Project' },
  { id: 'day', label: 'Day' },
] as const satisfies readonly { id: UsageGroup; label: string }[]

const TOP_ROWS = 8
const TOP_INSIGHTS = 3

/** AI Usage (SPEC-P2.4): what AI costs this period, where it goes and where it could be saved. */
export function UsagePanel() {
  const [period, setPeriod] = useState<UsagePeriod>('week')
  const [by, setBy] = useState<UsageGroup>('source')
  const summary = useUsageSummary(period, by)
  const waste = useUsageWaste(period)

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-display text-2xl font-semibold">AI Usage</h1>
        <Choice label="Period" options={PERIODS} value={period} onChange={setPeriod} />
      </header>
      {summary.isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {summary.error && <p className={ui.error}>{summary.error.message}</p>}
      {summary.data && <SummaryView summary={summary.data} by={by} onBy={setBy} />}
      {waste.data && <WasteView waste={waste.data} />}
    </div>
  )
}

function SummaryView({ summary, by, onBy }: { summary: UsageSummary; by: UsageGroup; onBy: (g: UsageGroup) => void }) {
  const totals = summary.totals
  if (!totals || totals.requests === 0) {
    return <p className="text-fg-muted">No AI usage recorded in this period yet.</p>
  }
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Tile label="Spent" value={formatUsd(totals.cost_usd)} hint={`${totals.requests} requests`} />
        <Tile label="Tokens" value={formatTokens(totals.input_tokens + totals.output_tokens)}
              hint={`${formatTokens(totals.output_tokens)} out`} />
        <Tile label="Cache saved" value={formatUsd(totals.cache_savings_usd)} hint="vs. no prompt caching" />
        <Tile label="Forecast" value={summary.forecast_cost_usd == null ? '—' : formatUsd(summary.forecast_cost_usd)}
              hint="at this pace" />
      </div>
      {summary.cost_basis && <p className={ui.hint}>Costs are {summary.cost_basis}.</p>}
      {summary.budget && <Budget budget={summary.budget} />}
      <Section title="Breakdown">
        <Choice label="Group by" options={GROUPS} value={by} onChange={onBy} />
        <table className="w-full text-sm">
          <thead className="text-left text-fg-subtle">
            <tr><th className="py-1 font-normal">{GROUPS.find((g) => g.id === by)?.label}</th>
              <th className="py-1 text-right font-normal">Tokens</th><th className="py-1 text-right font-normal">Cost</th></tr>
          </thead>
          <tbody>
            {summary.breakdown.slice(0, TOP_ROWS).map((row) => (
              <tr key={row.key} className="border-t border-line">
                <td className="selectable max-w-0 truncate py-1.5" title={row.key}>{row.key}</td>
                <td className="py-1.5 text-right tabular-nums">{formatTokens(row.input_tokens + row.output_tokens)}</td>
                <td className="py-1.5 text-right tabular-nums">{formatUsd(row.cost_usd)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>
      {!summary.claude_code && <p className={ui.hint}>Claude Code usage is read in desktop mode only.</p>}
    </>
  )
}

function Tile({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="rounded-lg border border-line bg-surface p-3">
      <p className="hud-label text-fg-subtle">{label}</p>
      <p className="font-display text-xl font-semibold tabular-nums">{value}</p>
      <p className={ui.hint}>{hint}</p>
    </div>
  )
}

const BUDGET_TEXT = { ok: 'Within budget', warning: 'Close to budget', over: 'Over budget' } as const

function Budget({ budget }: { budget: NonNullable<UsageSummary['budget']> }) {
  const percent = Math.min(budget.percent, 100)
  return (
    <div className="flex flex-col gap-1" aria-label="Budget">
      <div className="flex justify-between text-sm">
        <span>{BUDGET_TEXT[budget.status]}</span>
        <span className="tabular-nums">{formatUsd(budget.spent_usd)} of {formatUsd(budget.limit_usd)}</span>
      </div>
      <div className="h-1.5 rounded-full bg-subtle" role="meter" aria-valuenow={Math.round(budget.percent)}
           aria-valuemin={0} aria-valuemax={100} aria-label="Budget used">
        <div className={cx('h-full rounded-full', budget.status === 'ok' ? 'bg-accent' : 'bg-danger')}
             style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}

function WasteView({ waste }: { waste: WasteSummary }) {
  if (waste.insights.length === 0) return null
  return (
    <Section title="Where you could save" description={`Up to ${formatUsd(waste.wasted_usd)} of ${formatUsd(waste.spent_usd)}`}>
      <ul className="flex flex-col gap-3">
        {waste.insights.slice(0, TOP_INSIGHTS).map((insight) => (
          <li key={`${insight.detector}:${insight.scope}`} className="flex flex-col gap-0.5">
            <p className="text-sm font-medium">{insight.title} <span className="text-fg-subtle">· up to {formatUsd(insight.wasted_usd)}</span></p>
            <p className={ui.hint}>{insight.evidence}</p>
            <p className="text-sm text-fg-muted">Fix: {insight.fix}</p>
          </li>
        ))}
      </ul>
      {waste.note && <p className={ui.hint}>{waste.note}</p>}
    </Section>
  )
}
