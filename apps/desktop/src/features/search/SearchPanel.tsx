/* Local file and content search workspace (SPEC-P4.5, SPEC-P1.10d). */
import type { SearchIntent, SearchResults, SearchStatus } from 'api-client'
import { File, FileSearch as FileSearchIcon, FileText, Folder, FolderOpen, Search, SearchX, Sparkles } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { formatBytes } from 'shared/format'

import { EmptyState } from '../../components/EmptyState'
import { GlassCard } from '../../components/GlassCard'
import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { useDebouncedValue } from '../../lib/useDebouncedValue'
import { type FileRequest, fileRequest } from './intent'
import {
  type SearchMode, useContentResults, useFileResults, useOpenResult, useSearchIntent, useSearchStatus,
} from './queries'

const DEBOUNCE_MS = 150
const EXAMPLES = { files: ['invoice pdf from last month', 'slides'], content: ['meeting notes', 'project budget'] } as const
const MODES: { id: SearchMode; label: string }[] = [
  { id: 'files', label: 'Files' },
  { id: 'content', label: 'Contents' },
]

/** Search as you type (SPEC-P4.5): file names on every drive, or words and meaning in the chosen folders. Files
 * mode understands plain language ("invoice pdf from last month", SPEC-P4.4); Enter lets the model read it. */
export function SearchPanel() {
  const [text, setText] = useState('')
  const [mode, setMode] = useState<SearchMode>('files')
  // Both remember the text they were asked for, so they reset when the text changes.
  const [modelFor, setModelFor] = useState<string | null>(null)
  const [exactFor, setExactFor] = useState<string | null>(null)
  const settled = useDebouncedValue(text, DEBOUNCE_MS).trim()
  const open = useOpenResult()

  // An "Open" error belongs to the results it came from: a new search or tab clears it.
  const changeText = (value: string) => {
    setText(value)
    open.reset()
  }
  const changeMode = (value: SearchMode) => {
    setMode(value)
    open.reset()
  }

  const onKeyDown = (key: string) => {
    if (key === 'Escape') changeText('')
    if (key === 'Enter' && text.trim()) setModelFor(text.trim())
  }

  return (
    <WorkspacePage>
      <PageHeader icon={Search} title="Search" description="Find a file by name or search inside your indexed documents."
                  stats={<SearchStats />} />
      <GlassCard className="flex flex-col gap-3 rounded-2xl p-4">
        <div className="relative">
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-accent-text" />
          <input
            className={cx(ui.input, 'min-h-12 rounded-xl pl-10 text-base')}
            type="search"
            autoFocus
            aria-label="Search"
            placeholder={mode === 'files' ? 'File or folder name…' : 'What the document says…'}
            value={text}
            onChange={(e) => changeText(e.target.value)}
            onKeyDown={(e) => onKeyDown(e.key)}
          />
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div role="tablist" aria-label="Search in" className="flex gap-1 rounded-lg border border-line-strong bg-canvas/65 p-1">
            {MODES.map((m) => (
              <button key={m.id} type="button" role="tab" aria-selected={mode === m.id}
                      className={cx(ui.button, mode === m.id ? ui.primary : ui.secondary)} onClick={() => changeMode(m.id)}>
                {m.label}
              </button>
            ))}
          </div>
          <StatusLine mode={mode} />
        </div>
      </GlassCard>
      {!text.trim() && (
        <Section title="Try a search">
          <EmptyState icon={mode === 'files' ? FileSearchIcon : FileText}
                      title={mode === 'files' ? 'Type part of a name, or say what you mean' : 'Search what your documents say'}
                      actions={EXAMPLES[mode].map((example) => (
                        <button key={example} type="button" className={cx(ui.button, ui.secondary)} onClick={() => changeText(example)}>
                          {example}
                        </button>
                      ))} />
        </Section>
      )}
      {open.error && <p className={ui.error}>{open.error.message}</p>}
      {settled && (mode === 'files'
        ? <FileSearch text={settled} model={modelFor === settled} exact={exactFor === settled}
                      onExact={(on) => setExactFor(on ? settled : null)} onOpen={open.mutate} />
        : <ContentList text={settled} onOpen={open.mutate} />)}
    </WorkspacePage>
  )
}

/** What the index holds; nothing while search is off (the status line explains why). */
function SearchStats() {
  const { data } = useSearchStatus()
  if (!data?.available) return null
  const { files, content } = data
  return (
    <>
      {files && <StatTile label="Files indexed" value={files.files.toLocaleString()}
                          hint={files.scanning ? 'still indexing…' : 'on every drive'} />}
      {content && (
        <>
          <StatTile label="Documents" value={content.documents.toLocaleString()} hint="searchable inside" />
          <StatTile label="Folders" value={content.folders.length} hint="chosen in Settings" />
          <StatTile label="Meaning search" value={content.embeddings_available === false ? 'Off' : 'On'}
                    hint={content.embeddings_available === false ? 'keywords only' : 'finds related words'}
                    tone={content.embeddings_available === false ? 'warning' : 'good'} />
        </>
      )}
    </>
  )
}

type OpenFn = (arg: { path: string; action: 'open' | 'reveal' }) => void

interface FileSearchProps {
  text: string
  model: boolean
  exact: boolean
  onExact: (on: boolean) => void
  onOpen: OpenFn
}

/** Understand the text, show what was understood, then list the files it means. Waits for the understanding of new
 * text (a local, fast call) so it searches once; if understanding fails it searches the text as typed. */
function FileSearch({ text, model, exact, onExact, onOpen }: FileSearchProps) {
  const intent = useSearchIntent(text, model, !exact)
  let request: FileRequest | null = null
  if (exact || intent.isError) request = fileRequest(text, null)
  else if (intent.data && !intent.isPlaceholderData) request = fileRequest(text, intent.data)
  return (
    <>
      {exact
        ? <p className={ui.hint}>
            Searching the exact text.{' '}
            <button type="button" className="cursor-pointer underline" onClick={() => onExact(false)}>Understand it</button>
          </p>
        : intent.data && <Understood intent={intent.data} asked={model} onExact={() => onExact(true)} />}
      <FileList request={request} onOpen={onOpen} />
    </>
  )
}

/** The chips that say what the search was understood as, and the way out of it. */
function Understood({ intent, asked, onExact }: { intent: SearchIntent; asked: boolean; onExact: () => void }) {
  const chips = intent.query ? [`Name: ${intent.query}`, ...intent.labels] : intent.labels
  const hint = intent.model_available && !asked ? 'Press Enter to let the model read it.' : null
  if (intent.source === 'plain') return hint ? <p className={ui.hint}>{hint}</p> : null
  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <ul className="flex flex-wrap gap-1.5" aria-label="Understood as">
        {chips.map((chip) => (
          <li key={chip} className="rounded-full border border-line bg-subtle px-2 py-0.5 text-fg-muted">{chip}</li>
        ))}
      </ul>
      {intent.source === 'model' && (
        <span className="inline-flex items-center gap-1 text-accent" title="Understood by the model">
          <Sparkles aria-hidden className="size-3" />AI
        </span>
      )}
      <button type="button" className="cursor-pointer text-fg-subtle underline" onClick={onExact}>
        Search the exact text
      </button>
      {hint && <span className={ui.hint}>{hint}</span>}
    </div>
  )
}

function FileList({ request, onOpen }: { request: FileRequest | null; onOpen: OpenFn }) {
  const { data, error, isFetching } = useFileResults(request)
  return (
    <Results data={data} error={error} isFetching={isFetching}>
      {data?.results.map((r) => (
        <ResultRow key={r.path} path={r.path} onOpen={onOpen} title={r.name} subtitle={r.folder}
                   icon={r.is_dir ? <Folder aria-hidden className="size-4" /> : <File aria-hidden className="size-4" />}
                   meta={r.is_dir ? 'Folder' : `${formatBytes(r.size)} · ${new Date(r.modified * 1000).toLocaleDateString()}`} />
      ))}
    </Results>
  )
}

function ContentList({ text, onOpen }: { text: string; onOpen: OpenFn }) {
  const { data, error, isFetching } = useContentResults(text)
  return (
    <Results data={data} error={error} isFetching={isFetching}>
      {data?.results.map((r) => (
        <ResultRow key={r.path} path={r.path} onOpen={onOpen} title={r.name} subtitle={r.snippet}
                   icon={<File aria-hidden className="size-4" />}
                   meta={`${r.folder} · matched by ${r.matched_by.join(' + ')}`} />
      ))}
    </Results>
  )
}

interface ResultsProps {
  data: SearchResults<unknown> | undefined
  error: Error | null
  isFetching: boolean
  children: ReactNode
}

/** The shared frame around a result list: errors, "search is off", "nothing found". */
function Results({ data, error, isFetching, children }: ResultsProps) {
  if (error) return <p className={ui.error}>{error.message}</p>
  if (!data) return null
  if (!data.available) return <p className={ui.hint}>{data.reason}</p>
  if (data.results.length === 0) return isFetching ? null : (
    <Section title="Results">
      <EmptyState icon={SearchX} title="Nothing found.">Try fewer words, or switch between Files and Contents.</EmptyState>
    </Section>
  )
  return (
    <Section title="Results">
      <ul className="grid gap-2" aria-label="Results">
        {children}
      </ul>
    </Section>
  )
}

interface RowProps {
  path: string
  icon: ReactNode
  title: string
  subtitle: string
  meta: string
  onOpen: OpenFn
}

function ResultRow({ path, icon, title, subtitle, meta, onOpen }: RowProps) {
  return (
    <li className="workspace-row grid grid-cols-[auto_minmax(0,1fr)] items-start gap-3 rounded-lg border border-line bg-surface/60 p-3 sm:grid-cols-[auto_minmax(0,1fr)_auto]">
      <span className="rounded-lg bg-accent/10 p-2 text-accent-text">{icon}</span>
      <div className="flex min-w-0 flex-col gap-0.5">
        <p className="selectable truncate text-sm font-medium" title={path}>{title}</p>
        <p className="selectable line-clamp-2 text-xs text-fg-muted">{subtitle}</p>
        <p className={ui.hint}>{meta}</p>
      </div>
      <div className="col-start-2 flex flex-wrap gap-1 sm:col-start-3">
        <button type="button" className={cx(ui.button, ui.secondary)} aria-label={`Open ${title}`}
                onClick={() => onOpen({ path, action: 'open' })}>
          Open
        </button>
        <button type="button" className={cx(ui.button, ui.secondary)} aria-label={`Show ${title} in folder`}
                onClick={() => onOpen({ path, action: 'reveal' })}>
          <FolderOpen aria-hidden className="size-4" />
        </button>
      </div>
    </li>
  )
}

function StatusLine({ mode }: { mode: SearchMode }) {
  const { data } = useSearchStatus()
  const text = data ? describe(data, mode) : null
  return text ? <p className={ui.hint} role="status">{text}</p> : null
}

function describe(status: SearchStatus, mode: SearchMode): string | null {
  if (!status.available) return status.reason
  if (mode === 'files') {
    const files = status.files
    if (!files) return null
    const count = `${files.files.toLocaleString()} files indexed`
    return files.scanning ? `Indexing your drives… ${count} so far` : count
  }
  const content = status.content
  if (!content) return null
  if (content.folders.length === 0) return 'Choose folders in Settings to search inside documents.'
  const docs = `${content.documents.toLocaleString()} documents in ${content.folders.length} folder${content.folders.length === 1 ? '' : 's'}`
  return content.embeddings_available === false ? `${docs} · keyword search only: start Ollama for meaning search` : docs
}
