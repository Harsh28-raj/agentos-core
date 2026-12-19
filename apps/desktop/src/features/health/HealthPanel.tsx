/* System metrics, findings, and process review (SPEC-P2.5, SPEC-P1.10d). */
import type { HealthFinding, HealthReport, HealthStatus } from 'api-client'
import { Activity, AlertTriangle, Info, OctagonAlert, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { formatBytes } from 'shared/format'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { ProgressRing } from '../../components/ProgressRing'
import { Section } from '../../components/Section'
import { type StatTone, StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { useHealthReport } from './queries'

const STATUS: Record<HealthStatus, { text: string; tone?: StatTone }> = {
  ok: { text: 'All good', tone: 'good' },
  info: { text: 'All good', tone: 'good' },
  warning: { text: 'Needs attention', tone: 'danger' },
  critical: { text: 'Needs attention now', tone: 'danger' },
  unknown: { text: 'Not measured yet' },
}

const SEVERITY_ICON: Record<HealthFinding['severity'], ReactNode> = {
  info: <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-subtle" />,
  warning: <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />,
  critical: <OctagonAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />,
}

const gb = (bytes: number) => `${(bytes / 2 ** 30).toFixed(1)} GB`
const HIGH_PERCENT = 90 // the disk/RAM rule threshold (SPEC-P2.5)
/** Fixes are rule-based suggestions; the user decides (README "Disclaimer"). */
const FINDINGS_DISCLAIMER =
  'Fixes are automatic suggestions based on these readings. Check before you close an app or delete files.'

/** Laptop health (SPEC-P2.5): status, live metrics, findings with a fix, top processes. */
export function HealthPanel() {
  const { data, error, isPending, isFetching, refetch } = useHealthReport()
  return (
    <WorkspacePage>
      <PageHeader icon={Activity} title="Health" description="System activity, resource use, and what needs attention."
                  stats={data && <HealthStats report={data} />}>
        {(data || error) && (
          <button type="button" disabled={isFetching} className={cx(ui.button, ui.secondary)} onClick={() => void refetch()}>
            <RefreshCw aria-hidden className={cx('size-4', isFetching && 'motion-safe:animate-spin')} />
            {isFetching ? 'Refreshing…' : 'Refresh'}
          </button>
        )}
      </PageHeader>
      {isPending && <Section title="System status"><p className={ui.hint}>Waiting for the assistant to start…</p></Section>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && <ReportView report={data} />}
    </WorkspacePage>
  )
}

/** Status, CPU and memory up front; the status is the live region the page announces. */
function HealthStats({ report }: { report: HealthReport }) {
  const status = STATUS[report.status]
  const metrics = report.metrics
  const findings = report.findings.length
  return (
    <>
      <StatTile label="System status" value={status.text} tone={status.tone} announce
                hint={findings ? `${findings} ${findings === 1 ? 'finding' : 'findings'} below` : 'Nothing to fix'} />
      {metrics && (
        <>
          <StatTile label="CPU" value={`${metrics.cpu_percent.toFixed(0)}%`} hint="right now"
                    visual={<ProgressRing percent={metrics.cpu_percent} label="CPU" alarming={metrics.cpu_percent >= HIGH_PERCENT} />} />
          <StatTile label="Memory" value={`${metrics.ram_percent.toFixed(0)}%`}
                    hint={`${gb(metrics.ram_used_bytes)} of ${gb(metrics.ram_total_bytes)}`}
                    visual={<ProgressRing percent={metrics.ram_percent} label="Memory" alarming={metrics.ram_percent >= HIGH_PERCENT} />} />
        </>
      )}
    </>
  )
}

function ReportView({ report }: { report: HealthReport }) {
  return (
    <>
      {!report.metrics && (
        <Section title="Measurements">
          <EmptyState icon={Activity} title="No measurements yet">{report.reason}</EmptyState>
        </Section>
      )}
      {report.metrics && report.reason && <p className={ui.hint}>{report.reason}</p>}
      {report.metrics && <Metrics metrics={report.metrics} />}
      {report.findings.length > 0 && (
        <Section title="Findings">
          <ul className="flex flex-col gap-3">
            {report.findings.map((finding) => (
              <li key={`${finding.rule}:${finding.title}`} className="flex gap-2">
                {SEVERITY_ICON[finding.severity]}
                <div className="flex flex-col gap-0.5">
                  <p className="text-sm font-medium">{finding.title}</p>
                  <p className={ui.hint}>{finding.evidence}</p>
                  <p className="text-sm text-fg-muted">{finding.fix}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>
      )}
      {report.findings.length > 0 && <p className={ui.hint}>{FINDINGS_DISCLAIMER}</p>}
      {report.top_processes.length > 0 && (
        <Section title="Top processes" description="By CPU, as a share of the whole machine">
          <table className="w-full table-fixed text-sm">
            <thead className="text-xs text-fg-muted">
              <tr>
                <th scope="col" className="w-1/2 pb-2 text-left font-medium">Process</th>
                <th scope="col" className="pb-2 text-right font-medium">CPU</th>
                <th scope="col" className="pb-2 text-right font-medium">Memory</th>
              </tr>
            </thead>
            <tbody>
              {report.top_processes.map((p) => (
                <tr key={p.pid} className="border-t border-line first:border-t-0">
                  <td className="selectable py-1.5 pr-2 break-words">{p.name}</td>
                  <td className="py-1.5 text-right tabular-nums">{p.cpu_percent.toFixed(0)}%</td>
                  <td className="py-1.5 text-right tabular-nums">{p.rss_bytes == null ? '—' : formatBytes(p.rss_bytes)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Section>
      )}
    </>
  )
}

function Metrics({ metrics }: { metrics: NonNullable<HealthReport['metrics']> }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-3">
      {metrics.disks.map((disk) => (
        <Meter key={disk.mount} label={`Drive ${disk.mount}`} percent={disk.percent}
               hint={`${gb(disk.total_bytes - disk.used_bytes)} free`} />
      ))}
      {metrics.battery_percent != null && (
        <Meter label="Battery" percent={metrics.battery_percent} invert
               hint={metrics.battery_health_percent == null ? (metrics.battery_plugged ? 'plugged in' : 'on battery')
                 : `health ${metrics.battery_health_percent.toFixed(0)}%`} />
      )}
    </div>
  )
}

function Meter({ label, percent, hint, invert = false }: { label: string; percent: number; hint: string; invert?: boolean }) {
  const alarming = invert ? percent <= 100 - HIGH_PERCENT : percent >= HIGH_PERCENT
  return (
    <div className="glass-panel glass-tile flex min-w-0 flex-col items-center gap-2 rounded-xl p-3 text-center">
      <p className="text-sm font-medium text-fg">{label}</p>
      <ProgressRing className="progress-ring-large" percent={percent} label={label} alarming={alarming} />
      <p className={ui.hint}>{hint}</p>
    </div>
  )
}
