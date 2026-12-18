/* Chat and tools inside the Home dashboard (SPEC-P1.10c). */
import { CalendarDays, ChartNoAxesColumn, ChevronRight, CircleCheck, FileSearch, LayoutGrid, Mail, PenLine, Send, Zap } from 'lucide-react'
import { type FormEvent, useState } from 'react'
import { BRAND } from 'shared/brand'

import { useApi } from '../../lib/api/useApi'
import { setChatDraft } from '../../lib/chatDraft'
import { useNavigate } from '../../lib/navigation/useNavigate'
import { useBrief } from '../brief/queries'
import { WidgetBadge } from './WidgetBadge'

const SUGGESTIONS = [
  { label: 'Plan my day', prompt: 'Help me plan my day.' },
  { label: 'Summarize my mail', prompt: 'Summarize my important unread emails.' },
  { label: 'Help me write', prompt: 'Help me draft a message.' },
]

export function AssistantBadge() {
  const { status } = useApi()
  if (status?.state === 'ready') return <WidgetBadge tone="good">Online</WidgetBadge>
  const connecting = status?.state === 'starting' || status?.state === 'restarting'
  return <WidgetBadge>{connecting ? 'Starting' : 'Offline'}</WidgetBadge>
}

const count = (total: number, noun: string) => `${total} ${noun}${total === 1 ? '' : 's'}`

/** The assistant's opening message: today's numbers when the Brief has them, never made-up text. */
function Greeting() {
  const sections = useBrief().data?.sections
  const facts: string[] = []
  if (sections?.calendar.status === 'ok') facts.push(`${count(sections.calendar.events.length, 'event')} today`)
  if (sections?.mail.status === 'ok') facts.push(count(sections.mail.counts.important ?? 0, 'important email'))
  if (sections?.watches.status === 'ok') facts.push(`${count(sections.watches.followup_due.length, 'follow-up')} due`)

  return (
    <div className="command-message">
      <span aria-hidden="true" className="command-message-avatar"><i className="desktop-brand-mark" /></span>
      <div className="command-message-bubble">
        <p>{facts.length ? "Here's your day:" : 'What can I help you with?'}</p>
        {!!facts.length && (
          <ul aria-label="Your day">{facts.map((fact) => <li key={fact}><CircleCheck aria-hidden />{fact}</li>)}</ul>
        )}
      </div>
    </div>
  )
}

export function AssistantWidget() {
  const [draft, setDraft] = useState('')
  const navigate = useNavigate()

  function openDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const prompt = draft.trim()
    if (!prompt) return
    setChatDraft(prompt)
    navigate('chat')
  }

  return (
    <div className="command-assistant">
      <Greeting />
      <div className="command-assistant-suggestions">
        {SUGGESTIONS.map(({ label, prompt }) => (
          <button type="button" key={label} onClick={() => setDraft(prompt)}>{label}</button>
        ))}
      </div>
      <form className="command-assistant-form" onSubmit={openDraft}>
        <input
          className="selectable"
          aria-label="Ask the assistant"
          placeholder={`Message ${BRAND.name}…`}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="submit" aria-label="Open draft in Chat" disabled={!draft.trim()}>
          <Send aria-hidden />
        </button>
      </form>
    </div>
  )
}

const TOOL_LINKS = [
  { label: 'Write', panel: 'chat', draft: 'Help me draft a message.', Icon: PenLine },
  { label: 'Analyze', panel: 'chat', draft: 'Help me analyze a file.', Icon: ChartNoAxesColumn },
  { label: 'Summarize', panel: 'mail', Icon: Mail },
  { label: 'Schedule', panel: 'calendar', Icon: CalendarDays },
  { label: 'Follow up', panel: 'watches', Icon: Zap },
  { label: 'Find files', panel: 'search', Icon: FileSearch },
] as const

export function DashboardTools() {
  const navigate = useNavigate()

  return (
    <section className="command-tools glass-panel" aria-labelledby="command-tools-heading">
      <header className="command-widget-heading">
        <LayoutGrid aria-hidden className="command-widget-icon" />
        <h2 id="command-tools-heading">Tools</h2>
        <button type="button" aria-label="Open Extensions" onClick={() => navigate('extensions')}>
          <ChevronRight aria-hidden />
        </button>
      </header>
      <div className="command-tool-links">
        {TOOL_LINKS.map(({ label, Icon, ...tool }) => (
          <button type="button" key={label} onClick={() => {
            if ('draft' in tool) setChatDraft(tool.draft)
            navigate(tool.panel)
          }}>
            <Icon aria-hidden />
            {label}
          </button>
        ))}
      </div>
    </section>
  )
}
