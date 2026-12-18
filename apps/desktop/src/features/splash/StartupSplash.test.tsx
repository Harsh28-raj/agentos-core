import { act, fireEvent, render, screen } from '@testing-library/react'
import { vi } from 'vitest'

import { StartupSplash } from './StartupSplash'

describe('StartupSplash', () => {
  it('finishes after 2.5 seconds', () => {
    vi.useFakeTimers()
    const onComplete = vi.fn()
    render(<StartupSplash onComplete={onComplete} />)
    expect(screen.getByText('Initializing your workspace')).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(2500))
    expect(onComplete).toHaveBeenCalledTimes(1)
    vi.useRealTimers()
  })

  it('allows the startup screen to be skipped', () => {
    const onComplete = vi.fn()
    render(<StartupSplash onComplete={onComplete} />)
    fireEvent.click(screen.getByRole('button', { name: 'Skip intro' }))
    expect(onComplete).toHaveBeenCalledTimes(1)
  })
})
