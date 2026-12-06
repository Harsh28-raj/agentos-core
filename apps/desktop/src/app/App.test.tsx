import { fireEvent, screen } from '@testing-library/react'
import { Cog, House } from 'lucide-react'

import { markBriefOpened } from '../features/brief/firstOfDay'
import { renderWithQuery } from '../test/render'
import { App } from './App'
import type { Panel } from './panels'

const panels: Panel[] = [
  { id: 'one', title: 'One', icon: House, Component: () => <p>first panel</p> },
  { id: 'two', title: 'Two', icon: Cog, Component: () => <p>second panel</p> },
]

describe('App', () => {
  it('lists every registered panel and shows the first one', () => {
    renderWithQuery(<App panels={panels} />)
    expect(screen.getByRole('button', { name: 'One' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('button', { name: 'Two' })).toBeInTheDocument()
    expect(screen.getByText('first panel')).toBeInTheDocument()
  })

  it('switches the active panel on click (after the exit transition)', async () => {
    renderWithQuery(<App panels={panels} />)
    fireEvent.click(screen.getByRole('button', { name: 'Two' }))
    expect(await screen.findByText('second panel')).toBeInTheDocument()
    expect(screen.queryByText('first panel')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Two' })).toHaveAttribute('aria-current', 'page')
  })

  it('renders the default panels (home) outside the desktop shell', async () => {
    markBriefOpened() // not the day's first open, so the shell starts on Home (the Brief otherwise, SPEC-P6.5)
    renderWithQuery(<App />)
    expect(await screen.findByText('Running outside the desktop shell')).toBeInTheDocument()
  })
})
