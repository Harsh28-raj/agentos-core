import { useEffect } from 'react'

const QUERY = '(prefers-color-scheme: dark)'

/** Follows the OS light/dark setting by toggling `.dark` on <html> (the tokens in shared/tokens.css switch on it). */
export function useSystemTheme(): void {
  useEffect(() => {
    const media = window.matchMedia(QUERY)
    const apply = () => document.documentElement.classList.toggle('dark', media.matches)
    apply()
    media.addEventListener('change', apply)
    return () => media.removeEventListener('change', apply)
  }, [])
}
