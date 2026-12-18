import type { ExtensionState, ExtensionView, ExtensionsOverview } from 'api-client'
import { Puzzle, Search } from 'lucide-react'
import { useState } from 'react'

import { EmptyState } from '../../components/EmptyState'
import { GlassCard } from '../../components/GlassCard'
import { PageHeader } from '../../components/PageHeader'
import { Section } from '../../components/Section'
import { StatTile } from '../../components/StatTile'
import { cx, ui } from '../../components/ui'
import { WorkspacePage } from '../../components/WorkspacePage'
import { Available } from './Available'
import { PermissionList } from './PermissionList'
import {
  useDeleteExtensionSecret,
  useExtensionLogs,
  useExtensions,
  useRestartExtension,
  useSetExtensionEnabled,
  useSetExtensionSecret,
  useUninstallExtension,
} from './queries'

const STATE_TEXT: Record<ExtensionState, string> = {
  stopped: 'Not running',
  starting: 'Starting…',
  running: 'Running',
  crashed: 'Crashed, restarting',
  failed: 'Failed',
}

const NEEDS_RESTART: ReadonlySet<ExtensionState> = new Set(['failed', 'crashed'])

/** Installed extensions (SPEC-P2.6): state, tools, calls; turn on/off, restart, read the log, uninstall; plus what
 *  the registry offers, installed after a permission prompt (SPEC-P3.3 / P3.5). */
export function ExtensionsPanel() {
  const { data, error, isPending } = useExtensions()
  return (
    <WorkspacePage className="@container">
      <PageHeader icon={Puzzle} title="Extensions" description="Add tools to the assistant and see how each one is doing."
                  stats={data?.available && <ExtensionStats overview={data} />} />
      {isPending && <p className={ui.hint} role="status">Waiting for the assistant to start…</p>}
      {error && <p className={ui.error} role="alert">{error.message}</p>}
      {data && <Overview overview={data} />}
    </WorkspacePage>
  )
}

function ExtensionStats({ overview }: { overview: ExtensionsOverview }) {
  const { extensions, problems } = overview
  const running = extensions.filter((ext) => ext.enabled && ext.state === 'running').length
  const failing = extensions.filter((ext) => ext.enabled && NEEDS_RESTART.has(ext.state)).length + problems.length
  const tools = extensions.reduce((total, ext) => total + (ext.enabled ? ext.tools.length : 0), 0)
  return (
    <>
      <StatTile label="Installed" value={extensions.length} hint={`${extensions.filter((ext) => ext.enabled).length} turned on`} />
      <StatTile label="Running" value={running} hint="start when first needed" tone={running ? 'good' : undefined} />
      <StatTile label="Tools" value={tools} hint="for the assistant" />
      <StatTile label="Problems" value={failing} tone={failing ? 'danger' : 'good'} hint={failing ? 'see the cards below' : 'all healthy'} />
    </>
  )
}

function Overview({ overview }: { overview: ExtensionsOverview }) {
  if (!overview.available) return <p className={ui.hint}>{overview.reason}</p>
  return (
    <div className="grid items-start gap-4 @3xl:grid-cols-[minmax(0,1.55fr)_minmax(17rem,1fr)]">
      <Installed extensions={overview.extensions} />
      <div className="grid min-w-0 content-start gap-4">
        <Available />
        {overview.problems.length > 0 && (
          <Section title="Could not be loaded">
            <ul className="flex flex-col gap-1 text-sm">
              {overview.problems.map((problem) => (
                <li key={problem.folder} className="break-words">
                  <span className="font-medium">{problem.folder}</span>: <span className="text-fg-muted">{problem.reason}</span>
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>
    </div>
  )
}

function Installed({ extensions }: { extensions: ExtensionsOverview['extensions'] }) {
  const [query, setQuery] = useState('')
  const term = query.trim().toLocaleLowerCase()
  const matches = term
    ? extensions.filter((extension) => extension.name.toLocaleLowerCase().includes(term))
    : extensions
  return (
    <div className="grid min-w-0 content-start gap-3">
      <Section title="Installed" description="Extensions start the first time the assistant needs them.">
        {extensions.length > 0 && (
          <label className={ui.label}>
            Find installed extensions
            <span className="relative">
              <Search aria-hidden size={15} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-accent" />
              <input type="search" className={cx(ui.input, 'pl-9')} value={query}
                     onChange={(event) => setQuery(event.target.value)} />
            </span>
          </label>
        )}
        {extensions.length === 0 && (
          <EmptyState icon={Puzzle} title="No extensions are installed.">
            Pick one from Available to give the assistant new tools.
          </EmptyState>
        )}
        {extensions.length > 0 && matches.length === 0 && <p className={ui.hint} role="status">No matching extensions.</p>}
      </Section>
      {matches.map((ext) => <ExtensionCard key={ext.id} ext={ext} />)}
    </div>
  )
}

function ExtensionCard({ ext }: { ext: ExtensionView }) {
  const toggle = useSetExtensionEnabled()
  const restart = useRestartExtension()
  const [showLog, setShowLog] = useState(false)
  const failure = toggle.error ?? restart.error
  return (
    <GlassCard aria-label={ext.name} className="flex min-w-0 flex-col gap-3 rounded-xl p-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h2 className="flex flex-wrap items-center gap-2 font-display text-base font-semibold">
            {ext.name}
            <span className={ui.hint}>v{ext.version}</span>
            {ext.builtin && <span className="rounded-sm bg-subtle px-1.5 py-0.5 text-xs text-fg-muted">Built-in</span>}
          </h2>
          <p className="text-sm text-fg-muted">{ext.description || `By ${ext.publisher}`}</p>
        </div>
        <label className="flex shrink-0 cursor-pointer items-center gap-2 text-sm">
          <input type="checkbox" role="switch" checked={ext.enabled} disabled={toggle.isPending}
                 aria-label={`${ext.name} on`}
                 onChange={(e) => toggle.mutate({ id: ext.id, enabled: e.target.checked })} />
          {ext.enabled ? 'On' : 'Off'}
        </label>
      </header>

      <p className="rounded-lg border border-line bg-canvas/25 p-2.5 text-sm [overflow-wrap:anywhere]" role="status" aria-label={`${ext.name} state`}>
        <span className={cx('font-medium', NEEDS_RESTART.has(ext.state) && 'text-danger')}>
          {ext.enabled ? STATE_TEXT[ext.state] : 'Turned off'}
        </span>
        {ext.tools.length > 0 && <span className="text-fg-muted"> · tools: {ext.tools.join(', ')}</span>}
      </p>
      {ext.last_error && <p className={ui.error}>{ext.last_error}</p>}
      <PermissionList label={`${ext.name} permissions`} permissions={ext.permissions} />
      {ext.secrets.length > 0 && <Secrets ext={ext} />}
      <Calls usage={ext.usage} />

      <div className="flex flex-wrap items-center gap-2">
        {ext.enabled && NEEDS_RESTART.has(ext.state) && (
          <button type="button" className={cx(ui.button, ui.secondary)} disabled={restart.isPending}
                  onClick={() => restart.mutate(ext.id)}>
            {restart.isPending ? 'Restarting…' : 'Restart'}
          </button>
        )}
        <button type="button" className={cx(ui.button, ui.secondary)} aria-expanded={showLog}
                onClick={() => setShowLog((v) => !v)}>
          {showLog ? 'Hide log' : 'Show log'}
        </button>
        {!ext.builtin && <Uninstall ext={ext} />}
        {failure && <span className={ui.error}>{failure.message}</span>}
      </div>
      {showLog && <Log id={ext.id} />}
    </GlassCard>
  )
}

function Calls({ usage }: { usage: ExtensionView['usage'] }) {
  if (usage.calls === 0 && usage.denied === 0) return <p className={ui.hint}>Not used yet.</p>
  const parts = [
    `${usage.calls} ${usage.calls === 1 ? 'call' : 'calls'}`,
    usage.tool_errors + usage.failures > 0 && `${usage.tool_errors + usage.failures} failed`,
    usage.denied > 0 && `${usage.denied} declined`,
    `${usage.busy_s.toFixed(1)} s busy`,
    usage.last_call_at != null && `last ${new Date(usage.last_call_at * 1000).toLocaleTimeString()}`,
  ].filter(Boolean)
  return <p className={ui.hint}>{parts.join(' · ')}</p>
}

function Log({ id }: { id: string }) {
  const { data, error, isPending } = useExtensionLogs(id, true)
  if (isPending) return <p className={ui.hint}>Loading log…</p>
  if (error) return <p className={ui.error}>{error.message}</p>
  if (data.lines.length === 0) return <p className={ui.hint}>No log lines yet.</p>
  return (
    <pre className="selectable max-h-64 overflow-auto rounded-md bg-canvas p-3 font-mono text-xs text-fg-muted">
      {data.lines.join('\n')}
    </pre>
  )
}

/** Two clicks on purpose: uninstalling deletes the folder and the extension's saved secrets (SPEC-P3.3). */
function Uninstall({ ext }: { ext: ExtensionView }) {
  const uninstall = useUninstallExtension()
  const [confirming, setConfirming] = useState(false)
  if (!confirming) {
    return (
      <button type="button" className={cx(ui.button, ui.danger)} onClick={() => setConfirming(true)}>
        Uninstall
      </button>
    )
  }
  return (
    <span className="flex flex-wrap items-center gap-2" role="group" aria-label={`Uninstall ${ext.name}`}>
      <span className="text-sm">Remove {ext.name} and its saved secrets?</span>
      <button type="button" className={cx(ui.button, ui.danger)} disabled={uninstall.isPending}
              onClick={() => uninstall.mutate(ext.id)}>
        {uninstall.isPending ? 'Removing…' : 'Remove'}
      </button>
      <button type="button" className={cx(ui.button, ui.secondary)} disabled={uninstall.isPending}
              onClick={() => setConfirming(false)}>
        Keep
      </button>
      {uninstall.error && <span className={ui.error} role="alert">{uninstall.error.message}</span>}
    </span>
  )
}

/** Declared secrets (SPEC-P3.1): stored in the OS keychain; the value is never shown again. */
function Secrets({ ext }: { ext: ExtensionView }) {
  return (
    <div className="flex flex-col gap-2">
      {ext.secrets.map((secret) => <SecretField key={secret.name} ext={ext} secret={secret} />)}
    </div>
  )
}

function SecretField({ ext, secret }: { ext: ExtensionView; secret: ExtensionView['secrets'][number] }) {
  const [value, setValue] = useState('')
  const save = useSetExtensionSecret()
  const remove = useDeleteExtensionSecret()
  const failure = save.error ?? remove.error
  return (
    <form className="flex flex-col gap-1" onSubmit={(e) => {
      e.preventDefault()
      save.mutate({ id: ext.id, name: secret.name, value }, { onSuccess: () => setValue('') })
    }}>
      <label className={ui.label}>
        <span className="[overflow-wrap:anywhere]">
          {secret.name} {secret.set ? <span className="text-accent-text">· saved</span> : <span className="text-danger">· needed</span>}
        </span>
        {secret.description && <span className={ui.hint}>{secret.description}</span>}
        <input className={ui.input} type="password" autoComplete="off" value={value}
               aria-label={`${ext.name} ${secret.name}`} onChange={(e) => setValue(e.target.value)} />
      </label>
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className={cx(ui.button, ui.primary)} disabled={!value || save.isPending}>Save</button>
        {secret.set && (
          <button type="button" className={cx(ui.button, ui.danger)} disabled={remove.isPending}
                  onClick={() => remove.mutate({ id: ext.id, name: secret.name })}>
            Remove
          </button>
        )}
        {failure && <span className={ui.error}>{failure.message}</span>}
      </div>
    </form>
  )
}
