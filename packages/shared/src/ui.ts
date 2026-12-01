// Shared class strings built only from the semantic tokens (shared/tokens.css). Used by both apps and chat-ui.

export const focusRing =
  'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas'

const buttonBase = `inline-flex items-center justify-center gap-2 rounded-lg font-semibold text-sm transition-colors duration-150 disabled:opacity-50 disabled:cursor-not-allowed ${focusRing}`

export const btn = {
  primary: `${buttonBase} bg-accent text-accent-fg hover:bg-accent/90 px-4 py-2.5`,
  secondary: `${buttonBase} border border-line-strong bg-surface text-fg hover:bg-subtle px-4 py-2.5`,
  ghost: `${buttonBase} text-fg-muted hover:text-fg hover:bg-subtle px-3 py-2`,
  danger: `${buttonBase} bg-danger text-white hover:bg-danger/90 px-4 py-2.5 dark:text-canvas`,
  icon: `inline-flex items-center justify-center rounded-lg p-2 text-fg-muted hover:text-fg hover:bg-subtle transition-colors duration-150 disabled:opacity-40 disabled:cursor-not-allowed ${focusRing}`,
}

export const input =
  'w-full rounded-lg border border-line-strong bg-surface px-3 py-2.5 text-sm text-fg placeholder:text-fg-subtle transition-colors focus:outline-none focus:border-accent focus:ring-2 focus:ring-accent/25'

export const label = 'block text-sm font-semibold text-fg mb-1.5'

export const muted = 'text-fg-muted'

/** Small uppercase section label */
export const eyebrow = 'font-mono text-[11px] uppercase tracking-[0.14em] text-fg-subtle'
