import type { Watch, WatchEvent, WatchSuggestion } from 'api-client'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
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
  const watches = data?.watches ?? []
  const watching = watches.filter((w) => WATCHING.includes(w.status))
  const past = watches.filter((w) => !WATCHING.includes(w.status))
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Watches</h1>
      <p className="text-sm text-fg-muted">
        Get told when someone replies. Ask in Chat (&ldquo;tell me when Stripe replies&rdquo;) or pick a suggestion.
      </p>
      {isPending && <p className={ui.hint}>Waiting for the assistant to start…</p>}
      {error && <p className={ui.error}>{error.message}</p>}
      {data && (
        <Section title="Watching">
          {watching.length === 0 ? <p className={ui.hint}>Nothing watched yet.</p> : <WatchList watches={watching} />}
        </Section>
      )}
      <Suggestions />
      {past.length > 0 && (
        <Section title="Done">
          <WatchList watches={past} />
        </Section>
      )}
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
    <li className="flex flex-col gap-1 text-sm">
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate font-medium text-fg">{watch.label}</span>
        <span className={cx('text-xs', watch.status === 'followup_due' ? 'text-warning' : 'text-fg-muted')}>
          {STATUS_TEXT[watch.status]}
        </span>
      </div>
      {watch.last_event && <EventLine event={watch.last_event} />}
      {isWatching && (
        <div className="flex gap-2">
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
    <li className="flex items-center gap-2 text-sm">
      <span className="min-w-0 flex-1 truncate">{suggestion.label}</span>
      <span className="text-xs text-fg-muted">{date(suggestion.sent_at)}</span>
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
