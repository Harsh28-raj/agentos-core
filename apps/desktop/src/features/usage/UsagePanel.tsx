import type { UsageGroup, UsagePeriod, UsageSummary, WasteSummary } from 'api-client'
import { ChartNoAxesCombined, MessageSquare } from 'lucide-react'
import { useState } from 'react'
import { formatTokens, formatUsd } from 'shared/format'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { ProgressRing } from '../../components/ProgressRing'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { useNavigate } from '../../lib/navigation/useNavigate'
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
    <WorkspacePage className="@container">
      <PageHeader icon={ChartNoAxesCombined} title="AI Usage" description="What your AI tools cost and where you could save."
                  stats={summary.data && hasUsage(summary.data) && <UsageStats summary={summary.data} />}>
        <Choice label="Period" options={PERIODS} value={period} onChange={setPeriod} />
      </PageHeader>
      {summary.isPending && <p className={ui.hint} role="status">Waiting for the assistant to start…</p>}
      {summary.error && <p className={ui.error} role="alert">{summary.error.message}</p>}
      {summary.data && <SummaryView summary={summary.data} by={by} onBy={setBy} />}
      {waste.data && <WasteView waste={waste.data} />}
    </WorkspacePage>
  )
}

const hasUsage = (summary: UsageSummary) => Boolean(summary.totals && summary.totals.requests > 0)

/** Spend against the budget (when one is set), tokens, cache savings and the forecast. */
function UsageStats({ summary }: { summary: UsageSummary }) {
  const { totals, budget } = summary
  if (!totals) return null
  return (
    <>
      <StatTile label="Spent" value={formatUsd(totals.cost_usd)}
                hint={budget ? `of ${formatUsd(budget.limit_usd)} budget` : `${totals.requests} requests`}
                tone={budget && budget.status !== 'ok' ? 'danger' : undefined}
                visual={budget && <ProgressRing percent={budget.percent} alarming={budget.status !== 'ok'} />} />
      <StatTile label="Tokens" value={formatTokens(totals.input_tokens + totals.output_tokens)}
                hint={`${formatTokens(totals.output_tokens)} out`} />
      <StatTile label="Cache saved" value={formatUsd(totals.cache_savings_usd)} hint="vs. no prompt caching"
                tone={totals.cache_savings_usd > 0 ? 'good' : undefined} />
      <StatTile label="Forecast" hint="at this pace"
                value={summary.forecast_cost_usd == null ? '—' : formatUsd(summary.forecast_cost_usd)} />
    </>
  )
}

function SummaryView({ summary, by, onBy }: { summary: UsageSummary; by: UsageGroup; onBy: (g: UsageGroup) => void }) {
  const navigate = useNavigate()
  if (!hasUsage(summary)) {
    return (
      <Section title="This period">
        <EmptyState icon={ChartNoAxesCombined} title="No AI usage recorded in this period yet."
                    actions={<button type="button" className={cx(ui.button, ui.secondary)} onClick={() => navigate('chat')}>
                      <MessageSquare aria-hidden className="size-4" /> Open Chat
                    </button>}>
          Costs appear here as soon as the assistant or Claude Code makes a request.
        </EmptyState>
      </Section>
    )
  }
  return (
    <div className="grid min-w-0 gap-4">
      {summary.cost_basis && <p className={ui.hint}>Costs are {summary.cost_basis}.</p>}
      <div className={summary.budget ? 'grid items-start gap-4 @3xl:grid-cols-[minmax(0,1.65fr)_minmax(15rem,1fr)]' : 'grid gap-4'}>
        <Breakdown summary={summary} by={by} onBy={onBy} />
        {summary.budget && <Budget budget={summary.budget} />}
      </div>
      {!summary.claude_code && <p className={ui.hint}>Claude Code usage is read in desktop mode only.</p>}
    </div>
  )
}

function Breakdown({ summary, by, onBy }: { summary: UsageSummary; by: UsageGroup; onBy: (g: UsageGroup) => void }) {
  const rows = summary.breakdown.slice(0, TOP_ROWS)
  const highestCost = Math.max(0, ...rows.map((row) => row.cost_usd))
  return (
    <Section title="Breakdown">
      <Choice label="Group by" options={GROUPS} value={by} onChange={onBy} />
      <table className="w-full text-sm">
        <thead className="text-left text-fg-subtle">
          <tr>
            <th scope="col" className="py-1 font-normal">{GROUPS.find((group) => group.id === by)?.label}</th>
            <th scope="col" className="py-1 text-right font-normal">Tokens</th>
            <th scope="col" className="py-1 text-right font-normal">Cost</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className="border-t border-line">
              <th scope="row" className="selectable max-w-0 py-2 pr-3 text-left font-medium">
                <span className="block truncate" title={row.key}>{row.key}</span>
                <span className="mt-1.5 block h-1 overflow-hidden rounded-full bg-subtle/65" aria-hidden>
                  <span className="block h-full rounded-full bg-linear-to-r from-accent/65 to-accent"
                        style={{ width: `${highestCost > 0 ? (row.cost_usd / highestCost) * 100 : 0}%` }} />
                </span>
              </th>
              <td className="py-2 text-right tabular-nums">{formatTokens(row.input_tokens + row.output_tokens)}</td>
              <td className="py-2 pl-2 text-right tabular-nums">{formatUsd(row.cost_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Section>
  )
}

const BUDGET_TEXT = { ok: 'Within budget', warning: 'Close to budget', over: 'Over budget' } as const

function Budget({ budget }: { budget: NonNullable<UsageSummary['budget']> }) {
  const percent = Math.max(0, Math.min(budget.percent, 100))
  return (
    <Section title="Budget">
      <p className="font-display text-2xl font-semibold tabular-nums">{Math.round(budget.percent)}% used</p>
      <div className="flex flex-wrap justify-between gap-2 text-sm">
        <span>{BUDGET_TEXT[budget.status]}</span>
        <span className="tabular-nums text-fg-muted">
          {formatUsd(budget.spent_usd)} of {formatUsd(budget.limit_usd)}
        </span>
      </div>
      <div className="h-2.5 overflow-hidden rounded-full bg-subtle" role="meter" aria-valuenow={Math.round(percent)}
           aria-valuemin={0} aria-valuemax={100} aria-label="Budget used">
        <div className={cx('h-full rounded-full', budget.status === 'ok' ? 'bg-accent' : 'bg-danger')}
             style={{ width: `${percent}%` }} />
      </div>
    </Section>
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
