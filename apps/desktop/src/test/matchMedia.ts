/** jsdom has no matchMedia; tests override it with `mockMatchMedia`. */
export function mockMatchMedia(matches: boolean) {
  const listeners = new Set<() => void>()
  const media = {
    matches,
    media: '(prefers-color-scheme: dark)',
    addEventListener: (_: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) => listeners.delete(listener),
  }
  window.matchMedia = (() => media) as unknown as typeof window.matchMedia
  return {
    change(next: boolean) {
      media.matches = next
      listeners.forEach((listener) => listener())
    },
  }
}

