import type { HealthFinding, HealthReport, HealthStatus } from 'api-client'
import { AlertTriangle, CheckCircle2, CircleHelp, Info, OctagonAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { formatBytes } from 'shared/format'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { useHealthReport } from './queries'

const STATUS: Record<HealthStatus, { text: string; icon: ReactNode }> = {
  ok: { text: 'All good', icon: <CheckCircle2 aria-hidden className="size-5 text-accent-text" /> },
  info: { text: 'All good', icon: <CheckCircle2 aria-hidden className="size-5 text-accent-text" /> },
  warning: { text: 'Needs attention', icon: <AlertTriangle aria-hidden className="size-5 text-danger" /> },
  critical: { text: 'Needs attention now', icon: <OctagonAlert aria-hidden className="size-5 text-danger" /> },
  unknown: { text: 'Not measured yet', icon: <CircleHelp aria-hidden className="size-5 text-fg-subtle" /> },
}

const SEVERITY_ICON: Record<HealthFinding['severity'], ReactNode> = {
  info: <Info aria-hidden className="mt-0.5 size-4 shrink-0 text-fg-subtle" />,
  warning: <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />,
  critical: <OctagonAlert aria-hidden className="mt-0.5 size-4 shrink-0 text-danger" />,
}

const gb = (bytes: number) => `${(bytes / 2 ** 30).toFixed(1)} GB`

/** Laptop health (SPEC-P2.5): status, live metrics, findings with a fix, top processes. */
export function HealthPanel() {
  const { data, error, isPending } = useHealthReport()
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Health</h1>
      {isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && <ReportView report={data} />}
    </div>
  )
}

function ReportView({ report }: { report: HealthReport }) {
  const status = STATUS[report.status]
  return (
    <>
      <p className="flex items-center gap-2 text-lg font-medium" role="status">
        {status.icon}
        {status.text}
      </p>
      {report.reason && <p className={ui.hint}>{report.reason}</p>}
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
      {report.top_processes.length > 0 && (
        <Section title="Top processes" description="By CPU, as a share of the whole machine">
          <table className="w-full text-sm">
            <tbody>
              {report.top_processes.map((p) => (
                <tr key={p.pid} className="border-t border-line first:border-t-0">
                  <td className="selectable py-1.5">{p.name}</td>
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
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <Meter label="CPU" percent={metrics.cpu_percent} hint="right now" />
      <Meter label="Memory" percent={metrics.ram_percent}
             hint={`${gb(metrics.ram_used_bytes)} of ${gb(metrics.ram_total_bytes)}`} />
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

const HIGH_PERCENT = 90 // the disk/RAM rule threshold (SPEC-P2.5)

function Meter({ label, percent, hint, invert = false }: { label: string; percent: number; hint: string; invert?: boolean }) {
  const alarming = invert ? percent <= 100 - HIGH_PERCENT : percent >= HIGH_PERCENT
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-3">
      <p className="hud-label text-fg-subtle">{label}</p>
      <p className="font-display text-xl font-semibold tabular-nums">{percent.toFixed(0)}%</p>
      <div className="h-1.5 rounded-full bg-subtle" role="meter" aria-label={label} aria-valuenow={Math.round(percent)}
           aria-valuemin={0} aria-valuemax={100}>
        <div className={cx('h-full rounded-full', alarming ? 'bg-danger' : 'bg-accent')}
             style={{ width: `${Math.min(percent, 100)}%` }} />
      </div>
      <p className={ui.hint}>{hint}</p>
    </div>
  )
}
