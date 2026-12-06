import type { SearchResults, SearchStatus } from 'api-client'
import { File, Folder, FolderOpen } from 'lucide-react'
import { type ReactNode, useState } from 'react'
import { formatBytes } from 'shared/format'

import { cx, ui } from '../../components/ui'
import { useDebouncedValue } from '../../lib/useDebouncedValue'
import { type SearchMode, useContentResults, useFileResults, useOpenResult, useSearchStatus } from './queries'

const DEBOUNCE_MS = 150
const MODES: { id: SearchMode; label: string }[] = [
  { id: 'files', label: 'Files' },
  { id: 'content', label: 'Contents' },
]

/** Search as you type (SPEC-P4.5): file names on every drive, or words and meaning in the chosen folders. */
export function SearchPanel() {
  const [text, setText] = useState('')
  const [mode, setMode] = useState<SearchMode>('files')
  const settled = useDebouncedValue(text, DEBOUNCE_MS).trim()
  const open = useOpenResult()

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4 p-8">
      <h1 className="font-display text-2xl font-semibold">Search</h1>
      <input
        className={ui.input}
        type="search"
        autoFocus
        aria-label="Search"
        placeholder={mode === 'files' ? 'File or folder name…' : 'What the document says…'}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => e.key === 'Escape' && setText('')}
      />
      <div role="tablist" aria-label="Search in" className="flex gap-2">
        {MODES.map((m) => (
          <button key={m.id} type="button" role="tab" aria-selected={mode === m.id}
                  className={cx(ui.button, mode === m.id ? ui.primary : ui.secondary)} onClick={() => setMode(m.id)}>
            {m.label}
          </button>
        ))}
      </div>
      <StatusLine mode={mode} />
      {open.error && <p className={ui.error}>{open.error.message}</p>}
      {settled && (mode === 'files'
        ? <FileList text={settled} onOpen={open.mutate} />
        : <ContentList text={settled} onOpen={open.mutate} />)}
    </div>
  )
}

type OpenFn = (arg: { path: string; action: 'open' | 'reveal' }) => void

function FileList({ text, onOpen }: { text: string; onOpen: OpenFn }) {
  const { data, error, isFetching } = useFileResults(text)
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
  if (data.results.length === 0) return isFetching ? null : <p className={ui.hint}>Nothing found.</p>
  return (
    <ul className="flex flex-col divide-y divide-line rounded-lg border border-line bg-surface" aria-label="Results">
      {children}
    </ul>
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
    <li className="flex items-start gap-3 p-3">
      <span className="mt-0.5 text-fg-subtle">{icon}</span>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <p className="selectable truncate text-sm font-medium" title={path}>{title}</p>
        <p className="selectable line-clamp-2 text-xs text-fg-muted">{subtitle}</p>
        <p className={ui.hint}>{meta}</p>
      </div>
      <div className="flex shrink-0 gap-1">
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
