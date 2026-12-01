import { renderHook } from '@testing-library/react'

import { useDarkTheme } from './useDarkTheme'

describe('useDarkTheme', () => {
  it('turns the dark theme on', () => {
    document.documentElement.classList.remove('dark')
    renderHook(() => useDarkTheme())
    expect(document.documentElement).toHaveClass('dark')
  })
})
