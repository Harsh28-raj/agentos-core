import { cx } from '../../components/ui'

interface Props<T extends string> {
  label: string
  options: readonly { id: T; label: string }[]
  value: T
  onChange: (value: T) => void
}

/** A small segmented control (radio group semantics, keyboard reachable). */
export function Choice<T extends string>({ label, options, value, onChange }: Props<T>) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-line-strong p-0.5">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          role="radio"
          aria-checked={option.id === value}
          onClick={() => onChange(option.id)}
          className={cx(
            'cursor-pointer rounded px-2.5 py-1 text-xs font-medium',
            option.id === value ? 'bg-accent text-accent-fg' : 'text-fg-muted hover:bg-subtle',
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  )
}
