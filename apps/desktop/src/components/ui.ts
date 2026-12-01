/** Shared class recipes (CODING_RULES §6): one place for button, input and label styles, tokens only. */
export const ui = {
  button:
    'inline-flex cursor-pointer items-center justify-center gap-2 rounded-md px-3 py-1.5 text-sm font-medium disabled:cursor-not-allowed disabled:opacity-60',
  primary: 'bg-accent text-accent-fg hover:bg-accent/90',
  secondary: 'border border-line-strong bg-surface text-fg hover:bg-subtle',
  danger: 'border border-danger/40 text-danger hover:bg-danger/10',
  input:
    'selectable w-full rounded-md border border-line-strong bg-canvas px-3 py-1.5 text-sm text-fg placeholder:text-fg-subtle',
  label: 'flex flex-col gap-1 text-sm text-fg-muted',
  hint: 'text-xs text-fg-subtle',
  error: 'text-xs text-danger',
} as const

export const cx = (...classes: (string | false | null | undefined)[]) => classes.filter(Boolean).join(' ')
