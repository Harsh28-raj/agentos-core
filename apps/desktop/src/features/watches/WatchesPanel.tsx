import type { Watch, WatchEvent, WatchSuggestion } from 'api-client'
import { Radar, Plus } from 'lucide-react'
import { useState } from 'react'

import { EmptyState } from '../../components/EmptyState'
import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { setChatDraft } from '../../lib/chatDraft'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { followupRequest } from './followup'
import { useCreateWatch, useDismissSuggestion, useStopWatch, useWatches, useWatchSuggestions } from './queries'

const WATCHING: readonly string[] = ['active', 'followup_due', 'followed_up']

const STATUS_TEXT: Record<Watch['status'], string> = {
  active: 'Waiting',
  followup_due: 'No reply in 7 days',
  followed_up: 'Follow-up drafted, waiting',
  replied: 'Replied',
  stopped: 'Stopped',
}

const CATEGORY_TEXT = { interview: 'Interview invite', assignment: 'Assignment', rejection: 'Rejection', other: 'Reply' }

const date = (iso: string) => new Date(iso).toLocaleDateString([], { day: 'numeric', month: 'short' })

/** Watches (SPEC-P5.3): what the user waits for, what came back, and suggestions from sent mail. */
export function WatchesPanel() {
  const { data, error, isPending } = useWatches()
  const [followupsOnly, setFollowupsOnly] = useState(false)
  const navigate = useNavigate()
  const watches = data?.watches ?? []
  const watching = watches.filter((w) => WATCHING.includes(w.status))
  const past = watches.filter((w) => !WATCHING.includes(w.status))
  const followups = watching.filter((w) => w.status === 'followup_due')
  const visible = followupsOnly ? followups : watching
  const openChat = () => {
    setChatDraft('Tell me when ')
    navigate('chat')
  }
  return (
    <WorkspacePage className="@container">
      <PageHeader icon={Radar} title="Watches" description="Track replies and keep follow-ups in view."
                  stats={data && <WatchStats watching={watching.length} followups={followups.length}
                                             replied={past.filter((w) => w.status === 'replied').length} />}>
        <button type="button" className={cx(ui.button, ui.primary)} onClick={openChat}>
          <Plus aria-hidden size={17} />
          New watch in Chat
        </button>
      </PageHeader>
      {isPending && <p className={ui.hint} role="status">Waiting for the assistant to start…</p>}
      {error && <p className={ui.error} role="alert">{error.message}</p>}
      <div className="grid items-start gap-4 @3xl:grid-cols-[minmax(0,1.4fr)_minmax(17rem,1fr)]">
        {data && (
          <Section title="Watching">
            <WatchFilters activeCount={watching.length} followupCount={followups.length}
                          followupsOnly={followupsOnly} onChange={setFollowupsOnly} />
            {visible.length > 0 && <WatchList watches={visible} />}
            {visible.length === 0 && followupsOnly && <p className={ui.hint}>No follow-ups are due.</p>}
            {visible.length === 0 && !followupsOnly && (
              <EmptyState icon={Radar} title="Nothing watched yet."
                          actions={<button type="button" className={cx(ui.button, ui.secondary)} onClick={openChat}>
                            <Plus aria-hidden className="size-4" /> Start a watch
                          </button>}>
                Ask the assistant to tell you when someone replies, and it keeps an eye on your inbox.
              </EmptyState>
            )}
          </Section>
        )}
        <Suggestions />
      </div>
      {past.length > 0 && (
        <Section title="Done">
          <WatchList watches={past} />
        </Section>
      )}
    </WorkspacePage>
  )
}

function WatchStats({ watching, followups, replied }: { watching: number; followups: number; replied: number }) {
  const { data } = useWatchSuggestions()
  const suggestions = data?.connected ? data.suggestions.length : 0
  return (
    <>
      <StatTile label="Replies due" value={followups} tone={followups > 0 ? 'warning' : 'good'}
                hint={followups > 0 ? 'no reply in 7 days' : 'nothing overdue'} />
      <StatTile label="Watching" value={watching} hint="waiting for a reply" />
      <StatTile label="Replied" value={replied} hint="closed by a reply" />
      <StatTile label="Suggested" value={suggestions} hint="from your sent mail" />
    </>
  )
}

interface WatchFiltersProps {
  activeCount: number
  followupCount: number
  followupsOnly: boolean
  onChange: (followupsOnly: boolean) => void
}

function WatchFilters({ activeCount, followupCount, followupsOnly, onChange }: WatchFiltersProps) {
  return (
    <div role="group" aria-label="Show watches" className="flex flex-wrap gap-2 pb-1">
      <button type="button" aria-pressed={!followupsOnly} onClick={() => onChange(false)}
              className={cx(ui.button, followupsOnly ? ui.secondary : ui.primary)}>
        All active <span aria-hidden>{activeCount}</span>
      </button>
      <button type="button" aria-pressed={followupsOnly} onClick={() => onChange(true)}
              className={cx(ui.button, followupsOnly ? ui.primary : ui.secondary)}>
        Needs follow-up <span aria-hidden>{followupCount}</span>
      </button>
    </div>
  )
}

function WatchList({ watches }: { watches: Watch[] }) {
  return (
    <ul className="flex flex-col gap-3" aria-label="Watches">
      {watches.map((watch) => <WatchRow key={watch.id} watch={watch} />)}
    </ul>
  )
}

function WatchRow({ watch }: { watch: Watch }) {
  const stop = useStopWatch()
  const navigate = useNavigate()
  const draft = () => {
    setChatDraft(followupRequest(watch))
    navigate('chat')
  }
  const isWatching = WATCHING.includes(watch.status)
  return (
    <li className="workspace-row flex min-w-0 flex-col gap-2 rounded-lg border border-line bg-canvas/25 p-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-medium text-fg">{watch.label}</span>
        <span className={cx('max-w-1/2 rounded-full bg-subtle/70 px-2 py-0.5 text-right text-xs', watch.status === 'followup_due' ? 'text-warning' : 'text-fg-muted')}>
          {STATUS_TEXT[watch.status]}
        </span>
      </div>
      {watch.last_event && <EventLine event={watch.last_event} />}
      {isWatching && (
        <div className="flex flex-wrap gap-2">
          {watch.status === 'followup_due' && (
            <button type="button" className={cx(ui.button, ui.primary)} onClick={draft}>
              Draft follow-up
            </button>
          )}
          <button type="button" className={cx(ui.button, ui.secondary)} disabled={stop.isPending}
                  onClick={() => stop.mutate(watch.id)} aria-label={`Stop watching ${watch.label}`}>
            Stop
          </button>
        </div>
      )}
    </li>
  )
}

function EventLine({ event }: { event: WatchEvent }) {
  if (event.type !== 'reply') return null
  return (
    <p className="selectable text-xs text-fg-muted">
      <span className={cx('font-semibold', event.category === 'interview' ? 'text-accent' : 'text-fg')}>
        {CATEGORY_TEXT[event.category]}
      </span>
      {` · ${date(event.received)} · ${event.sender}: ${event.subject}`}
    </p>
  )
}

function Suggestions() {
  const { data } = useWatchSuggestions()
  if (!data?.connected || data.suggestions.length === 0) return null
  return (
    <Section title="Suggested" description="Sent in the last 14 days, no reply yet.">
      <ul className="flex flex-col gap-2" aria-label="Suggestions">
        {data.suggestions.map((s) => <SuggestionRow key={s.thread_id} suggestion={s} />)}
      </ul>
    </Section>
  )
}

function SuggestionRow({ suggestion }: { suggestion: WatchSuggestion }) {
  const create = useCreateWatch()
  const dismiss = useDismissSuggestion()
  const watch = () =>
    create.mutate({
      kind: suggestion.kind,
      label: suggestion.label,
      thread_id: suggestion.thread_id,
      contact: suggestion.contact,
      since: suggestion.sent_at,
    })
  const busy = create.isPending || dismiss.isPending
  return (
    <li className="workspace-row grid grid-cols-[auto_auto] items-center justify-start gap-2 rounded-lg border border-line bg-canvas/25 p-3 text-sm">
      <span className="col-span-2 break-words font-medium">{suggestion.label}</span>
      <span className="col-span-2 text-xs text-fg-muted">{date(suggestion.sent_at)}</span>
      <button type="button" className={cx(ui.button, ui.primary)} disabled={busy} onClick={watch}
              aria-label={`Watch ${suggestion.label}`}>
        Watch
      </button>
      <button type="button" className={cx(ui.button, ui.secondary)} disabled={busy}
              onClick={() => dismiss.mutate(suggestion.thread_id)} aria-label={`Dismiss ${suggestion.label}`}>
        Dismiss
      </button>
    </li>
  )
}
