import { renderHook } from '@testing-library/react'

import { mockMatchMedia } from '../test/matchMedia'
import { useSystemTheme } from './useSystemTheme'

describe('useSystemTheme', () => {
  it('follows the OS preference and its changes', () => {
    const media = mockMatchMedia(true)
    const { unmount } = renderHook(() => useSystemTheme())
    expect(document.documentElement).toHaveClass('dark')
    media.change(false)
    expect(document.documentElement).not.toHaveClass('dark')
    unmount()
    media.change(true) // listener removed on unmount
    expect(document.documentElement).not.toHaveClass('dark')
  })
})
