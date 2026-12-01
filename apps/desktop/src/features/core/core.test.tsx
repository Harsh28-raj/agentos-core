import { render, screen } from '@testing-library/react'

import { AiCore } from './AiCore'
import { coreLook, type CoreState } from './look'

const STATES: CoreState[] = ['offline', 'starting', 'ready', 'restarting', 'failed', 'stopped']

describe('coreLook', () => {
  it.each(STATES)('gives %s a complete look', (state) => {
    const look = coreLook(state)
    expect(look.primary).toMatch(/^#[0-9A-F]{6}$/i)
    expect(look.energy).toBeGreaterThan(0)
    expect(look.energy).toBeLessThanOrEqual(1)
    expect(look.label).toMatch(/^Core /)
  })

  it('makes a working core brighter than an offline one', () => {
    expect(coreLook('ready').energy).toBeGreaterThan(coreLook('offline').energy)
  })
})

describe('AiCore', () => {
  it('falls back to the CSS core when WebGL is unavailable (jsdom)', () => {
    render(<AiCore state="ready" />)
    expect(screen.getByTestId('core-fallback')).toBeInTheDocument()
  })
})
