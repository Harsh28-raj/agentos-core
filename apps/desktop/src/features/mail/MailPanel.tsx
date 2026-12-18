/* Daily mail summary, message groups, and login-code placement (SPEC-P5.2a/b, SPEC-P1.10d). */
import type { MailDigest, MailItem, MailTriage } from 'api-client'

import { Mail } from 'lucide-react'

import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { ConnectGoogleCard } from '../settings/ConnectGoogleCard'
import { OtpCard } from './OtpCard'
import { useMailDigest, useMailTriage } from './queries'

const GROUPS = [
  { id: 'important', title: 'Important', empty: 'Nothing important.' },
  { id: 'fyi', title: 'FYI', empty: 'Nothing else.' },
  { id: 'promo', title: 'Promotions', empty: 'No promotions.' },
] as const

const time = (iso: string) => new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })

/** The past day's mail by class, with the OTP card on top (SPEC-P5.2a). The label digest shows first; the model's
 *  triage and summary replace it when they arrive (SPEC-P5.2b). Read-only. */
export function MailPanel() {
  const { data, error, isPending } = useMailDigest()
  const triage = useMailTriage()
  const shown = triage.data ?? data
  return (
    <WorkspacePage>
      <PageHeader icon={Mail} title="Mail" description="Review recent messages by priority."
                  stats={shown?.connected && <MailStats digest={shown} sorted={Boolean(triage.data)} />} />
      <OtpCard />
      {isPending && !shown && <Section title="Recent mail"><p className={ui.hint}>Waiting for the assistant to start…</p></Section>}
      {error && !shown && <p className={ui.error}>{error.message}</p>}
      {shown?.connected && <SummaryView triage={triage.data} isPending={triage.isPending} />}
      {shown && <DigestView digest={shown} />}
    </WorkspacePage>
  )
}

function MailStats({ digest, sorted }: { digest: MailDigest; sorted: boolean }) {
  const important = digest.counts.important ?? 0
  return (
    <>
      <StatTile label="Important" value={important} hint="need your eyes" tone={important > 0 ? 'warning' : 'good'} />
      <StatTile label="Messages" value={digest.total} hint={`in the last ${digest.hours} hours`} />
      <StatTile label="Promotions" value={digest.counts.promo ?? 0} hint="kept out of the way" />
      <StatTile label="Sorted by" value={sorted ? 'Assistant' : 'Gmail labels'}
                hint={sorted ? 'with a summary' : 'until the assistant reads them'} />
    </>
  )
}

function SummaryView({ triage, isPending }: { triage: MailTriage | undefined; isPending: boolean }) {
  let body = <p className={ui.hint}>Summary unavailable right now. The lists use Gmail's labels.</p>
  if (isPending) body = <p className={ui.hint}>Summarising…</p>
  else if (triage?.summary) body = <p className="selectable text-sm text-fg">{triage.summary}</p>
  return <Section title="Summary">{body}</Section>
}

function DigestView({ digest }: { digest: MailDigest }) {
  if (!digest.connected) return <ConnectGoogleCard service="Google Mail" icon={Mail} invitation="Connect your inbox" />
  const spam = digest.counts.spam ?? 0
  return (
    <>
      <p className="text-sm text-fg-muted">
        {`${digest.total} messages in the last ${digest.hours} hours`}
        {spam > 0 && ` (${spam} spam, not shown)`}
      </p>
      <div className="@container">
        <div className="grid items-start gap-4 @min-[40rem]:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)] @min-[40rem]:[&>section:first-child]:row-span-2">
          {GROUPS.map((group) => {
            const items = digest.messages.filter((m) => m.class === group.id)
            return (
              <Section key={group.id} title={`${group.title} (${digest.counts[group.id] ?? 0})`}>
                {items.length === 0 ? (
                  <p className={ui.hint}>{group.empty}</p>
                ) : (
                  <ul className="grid gap-2" aria-label={group.title}>
                    {items.map((item) => <MailRow key={item.id} item={item} />)}
                  </ul>
                )}
              </Section>
            )
          })}
        </div>
      </div>
    </>
  )
}

function MailRow({ item }: { item: MailItem }) {
  return (
    <li className="workspace-row flex flex-wrap items-start gap-2 rounded-lg border border-line bg-surface/55 p-3 text-sm">
      <time dateTime={item.received} className="shrink-0 rounded-md bg-accent/10 px-2 py-0.5 font-mono text-xs tabular-nums text-accent-text">{time(item.received)}</time>
      <span className="selectable flex min-w-0 flex-1 flex-col">
        <span className="flex items-center gap-2">
          <span className="truncate font-medium text-fg">{item.subject}</span>
          {item.source === 'model' && (
            <span title="Classed by the assistant" className="shrink-0 rounded bg-accent/12 px-1 text-[10px] font-semibold text-accent">
              AI
            </span>
          )}
        </span>
        <span className="truncate text-xs text-fg-muted">{item.sender}</span>
        {item.snippet && <span className="line-clamp-2 text-xs text-fg-subtle">{item.snippet}</span>}
      </span>
    </li>
  )
}
