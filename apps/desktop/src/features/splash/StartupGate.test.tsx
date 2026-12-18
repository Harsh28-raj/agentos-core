import { render, screen } from '@testing-library/react'

import { saveAppearance } from '../appearance/preferences'
import { StartupGate } from './StartupGate'

describe('StartupGate', () => {
  beforeEach(() => localStorage.clear())

  it('opens the app immediately when the intro is disabled', () => {
    saveAppearance({ splash: false, sound: true })
    render(<StartupGate><p>Workspace ready</p></StartupGate>)
    expect(screen.getByText('Workspace ready')).toBeInTheDocument()
    expect(screen.queryByText('Initializing your workspace')).not.toBeInTheDocument()
  })
})
