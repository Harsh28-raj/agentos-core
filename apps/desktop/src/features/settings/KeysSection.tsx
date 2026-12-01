import type { KeyStatus, Provider } from 'api-client'
import { CircleCheck, CircleDashed, CircleSlash, type LucideIcon } from 'lucide-react'
import { type FormEvent, useState } from 'react'

import { Section } from '../../components/Section'
import { cx, ui } from '../../components/ui'
import { PROVIDERS } from './providers'
import { useProviderKey } from './queries'

const STATUS: Record<KeyStatus, { label: string; icon: LucideIcon }> = {
  set: { label: 'Saved', icon: CircleCheck },
  not_set: { label: 'Not set', icon: CircleDashed },
  unavailable: { label: 'Keychain unavailable', icon: CircleSlash },
}

interface Props {
  keys: Record<Provider, KeyStatus>
  onRestartNeeded: () => void
}

/** API keys go to the OS keychain; they are never shown again after saving. */
export function KeysSection({ keys, onRestartNeeded }: Props) {
  return (
    <Section title="AI keys" description="Kept in the keychain of this computer. Never shown again after saving.">
      {PROVIDERS.map((provider) => (
        <KeyRow key={provider.id} {...provider} status={keys[provider.id]} onRestartNeeded={onRestartNeeded} />
      ))}
    </Section>
  )
}

interface RowProps {
  id: Provider
  name: string
  hint: string
  status: KeyStatus
  onRestartNeeded: () => void
}

function KeyRow({ id, name, hint, status, onRestartNeeded }: RowProps) {
  const [value, setValue] = useState('')
  const mutation = useProviderKey()
  const { label, icon: Icon } = STATUS[status]

  const save = (event: FormEvent) => {
    event.preventDefault()
    mutation.mutate(
      { provider: id, value },
      {
        onSuccess: () => {
          setValue('')
          onRestartNeeded()
        },
      },
    )
  }
  const remove = () => mutation.mutate({ provider: id, value: null }, { onSuccess: onRestartNeeded })

  return (
    <form onSubmit={save} className="flex flex-col gap-1 border-t border-line pt-3 first-of-type:border-t-0 first-of-type:pt-0">
      <div className="flex items-center justify-between">
        <span className="text-sm font-medium text-fg">{name}</span>
        <span className="flex items-center gap-1 text-xs text-fg-muted">
          <Icon aria-hidden size={14} /> {label}
        </span>
      </div>
      <div className="flex gap-2">
        <input
          type="password"
          autoComplete="off"
          aria-label={`${name} API key`}
          placeholder={status === 'set' ? 'Paste a new key to replace it' : 'Paste your key'}
          className={ui.input}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          disabled={status === 'unavailable'}
        />
        <button type="submit" className={cx(ui.button, ui.primary)} disabled={!value.trim() || mutation.isPending}>
          Save
        </button>
        {status === 'set' && (
          <button type="button" className={cx(ui.button, ui.danger)} onClick={remove} disabled={mutation.isPending}>
            Remove
          </button>
        )}
      </div>
      <p className={ui.hint}>{hint}</p>
      {mutation.error && <p className={ui.error}>{mutation.error.message}</p>}
    </form>
  )
}
