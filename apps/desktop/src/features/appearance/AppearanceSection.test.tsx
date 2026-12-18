import { fireEvent, render, screen } from '@testing-library/react'
import { AppearanceSection } from './AppearanceSection'
import { readAppearance } from './preferences'

describe('appearance preferences', () => {
  beforeEach(() => localStorage.clear())
  it('persists the startup controls', () => {
    render(<AppearanceSection />)
    fireEvent.click(screen.getByLabelText('Show startup intro'))
    fireEvent.click(screen.getByLabelText('Play startup sound'))
    expect(readAppearance()).toEqual({ splash: false, sound: false })
  })
  it('uses defaults for malformed storage', () => {
    localStorage.setItem('agentos.appearance', '{')
    expect(readAppearance()).toEqual({ splash: true, sound: true })
  })
})
