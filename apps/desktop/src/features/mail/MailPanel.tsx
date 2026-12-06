import type { MailDigest, MailItem, MailTriage } from 'api-client'

import { Section } from '../../components/Section'
import { ui } from '../../components/ui'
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
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Mail</h1>
      <OtpCard />
      {isPending && !shown && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && !shown && <p className={ui.error}>{error.message}</p>}
      {shown?.connected && <SummaryView triage={triage.data} isPending={triage.isPending} />}
      {shown && <DigestView digest={shown} />}
    </div>
  )
}

function SummaryView({ triage, isPending }: { triage: MailTriage | undefined; isPending: boolean }) {
  let body = <p className={ui.hint}>Summary unavailable right now. The lists use Gmail's labels.</p>
  if (isPending) body = <p className={ui.hint}>Summarising…</p>
  else if (triage?.summary) body = <p className="selectable text-sm text-fg">{triage.summary}</p>
  return <Section title="Summary">{body}</Section>
}

function DigestView({ digest }: { digest: MailDigest }) {
  if (!digest.connected) return <p className={ui.hint}>Google is not connected. Connect it in Settings → Google.</p>
  const spam = digest.counts.spam ?? 0
  return (
    <>
      <p className="text-sm text-fg-muted">
        {`${digest.total} messages in the last ${digest.hours} hours`}
        {spam > 0 && ` (${spam} spam, not shown)`}
      </p>
      {GROUPS.map((group) => {
        const items = digest.messages.filter((m) => m.class === group.id)
        return (
          <Section key={group.id} title={`${group.title} (${digest.counts[group.id] ?? 0})`}>
            {items.length === 0 ? (
              <p className={ui.hint}>{group.empty}</p>
            ) : (
              <ul className="flex flex-col gap-2" aria-label={group.title}>
                {items.map((item) => <MailRow key={item.id} item={item} />)}
              </ul>
            )}
          </Section>
        )
      })}
    </>
  )
}

function MailRow({ item }: { item: MailItem }) {
  return (
    <li className="flex gap-3 text-sm">
      <span className="w-14 shrink-0 tabular-nums text-fg-muted">{time(item.received)}</span>
      <span className="selectable flex min-w-0 flex-col">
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
