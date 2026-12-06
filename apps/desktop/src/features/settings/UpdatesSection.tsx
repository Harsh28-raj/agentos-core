import { Download, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { BRAND } from 'shared/brand'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { checkForUpdate, confirmAction, installUpdate, onUpdateAvailable, type UpdateInfo } from '../../lib/tauri'

interface Props {
  check?: () => Promise<UpdateInfo | null>
  install?: () => Promise<void>
  confirm?: (message: string, title: string) => Promise<boolean>
  subscribe?: typeof onUpdateAvailable
}

const INSTALL_QUESTION =
  'The app closes, installs the update and opens again. A chat that is still answering stops. Install now?'

/** Settings → Updates (SPEC-P7.1): current version, check now, install a verified update after asking. */
export function UpdatesSection({
  check = checkForUpdate,
  install = installUpdate,
  confirm = confirmAction,
  subscribe = onUpdateAvailable,
}: Props) {
  const [info, setInfo] = useState<UpdateInfo | null>(null)
  const [busy, setBusy] = useState<'checking' | 'installing' | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [checked, setChecked] = useState(false)

  useEffect(() => {
    let unlisten: (() => void) | undefined
    let active = true
    void subscribe((found) => setInfo(found)).then((stop) => {
      if (active) unlisten = stop
      else stop()
    })
    return () => {
      active = false
      unlisten?.()
    }
  }, [subscribe])

  const run = async (kind: 'checking' | 'installing', action: () => Promise<void>) => {
    setBusy(kind)
    setError(null)
    try {
      await action()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(null)
    }
  }

  const checkNow = () =>
    run('checking', async () => {
      setInfo(await check())
      setChecked(true)
    })

  const installNow = async () => {
    if (!(await confirm(INSTALL_QUESTION, 'Install update'))) return
    await run('installing', install)
  }

  return (
    <Section title="Updates" description={`Only releases signed by the ${BRAND.name} maintainers are installed.`}>
      {info?.state === 'disabled' && <p className={ui.hint}>Updates are not set up in this build.</p>}
      {info?.state === 'upToDate' && checked && <p className="text-sm text-fg">Version {info.current} is the newest.</p>}
      {info?.state === 'available' && (
        <div className="flex flex-col gap-2">
          <p className="text-sm text-fg">
            Version {info.version} is available (you have {info.current}).
          </p>
          {info.notes && <p className="selectable whitespace-pre-line text-sm text-fg-muted">{info.notes}</p>}
        </div>
      )}
      <div className="flex gap-2">
        <button type="button" className={cx(ui.button, ui.secondary)} onClick={checkNow} disabled={busy !== null}>
          <RefreshCw aria-hidden size={14} />
          {busy === 'checking' ? 'Checking…' : 'Check for updates'}
        </button>
        {info?.state === 'available' && (
          <button type="button" className={cx(ui.button, ui.primary)} onClick={installNow} disabled={busy !== null}>
            <Download aria-hidden size={14} />
            {busy === 'installing' ? 'Downloading…' : 'Install and restart'}
          </button>
        )}
      </div>
      {error && <p className={ui.error}>{error}</p>}
    </Section>
  )
}
