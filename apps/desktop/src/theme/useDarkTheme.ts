import { useEffect } from 'react'

/** The desktop app is dark-only (D-42, SPEC-P1.10): sets `.dark` on <html> once. */
export function useDarkTheme(): void {
  useEffect(() => {
    document.documentElement.classList.add('dark')
  }, [])
}
