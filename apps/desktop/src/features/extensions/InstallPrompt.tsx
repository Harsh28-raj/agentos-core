import type { RegistryEntry } from 'api-client'
import { useState } from 'react'

import { cx, ui } from '../../components/ui'
import { PermissionList } from './PermissionList'
import { useInstallExtension } from './queries'

interface Props {
  entry: RegistryEntry
  onDone: () => void
}

/** The permission prompt (SPEC-P3.3 / P3.5): what the release may do, in plain words, before anything downloads. The
 *  core installs only with exactly this approval and refuses a release that asks for more. */
export function InstallPrompt({ entry, onDone }: Props) {
  const install = useInstallExtension()
  const [trusted, setTrusted] = useState(false)
  const verb = entry.installed_version ? 'Update' : 'Install'
  const blocked = install.isPending || (entry.full_trust && !trusted)
  return (
    <form
      aria-label={`${verb} ${entry.name}`}
      className="flex flex-col gap-3 rounded-md border border-line-strong bg-canvas p-3"
      onSubmit={(e) => {
        e.preventDefault()
        install.mutate(entry, { onSuccess: onDone })
      }}
    >
      <p className="text-sm font-medium">
        {entry.installed_version
          ? `Update ${entry.name} from v${entry.installed_version} to v${entry.version}?`
          : `Install ${entry.name} v${entry.version} by ${entry.publisher}?`}
      </p>
      <p className={ui.hint}>It will be allowed to:</p>
      <PermissionList label={`${entry.name} asks for`} permissions={entry.permissions} />
      {entry.full_trust && (
        <label className="flex items-start gap-2 text-sm text-danger">
          <input type="checkbox" checked={trusted} onChange={(e) => setTrusted(e.target.checked)} />
          I understand this extension can do anything I can on this computer.
        </label>
      )}
      <p className={ui.hint}>
        The download is checked against the publisher&apos;s signature first. A signature shows who published it, not
        that it is safe.
      </p>
      <div className="flex items-center gap-2">
        <button type="submit" className={cx(ui.button, ui.primary)} disabled={blocked}>
          {install.isPending ? `${verb === 'Install' ? 'Installing' : 'Updating'}…` : verb}
        </button>
        <button type="button" className={cx(ui.button, ui.secondary)} disabled={install.isPending} onClick={onDone}>
          Cancel
        </button>
        {install.error && <span className={ui.error} role="alert">{install.error.message}</span>}
      </div>
    </form>
  )
}
