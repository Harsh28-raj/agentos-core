import { fireEvent, screen } from '@testing-library/react'
import { Cog, House } from 'lucide-react'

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

  it('keeps the reference sidebar order and exposes secondary panels through More', () => {
    renderWithQuery(<App />)
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(Array.from(nav.querySelectorAll('button:not([aria-expanded])')).slice(0, 8).map((item) => item.textContent))
      .toEqual(['Home', 'Chat', 'Brief', 'Search', 'Calendar', 'Mail', 'Health', 'Settings'])
    expect(screen.queryByRole('button', { name: 'Watches' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'More' }))
    expect(screen.getByRole('button', { name: 'Watches' })).toBeVisible()
  })

  it('renders the default panels (home) outside the desktop shell', async () => {
    renderWithQuery(<App />)
    expect(await screen.findByText('Running outside the desktop shell')).toBeInTheDocument()
  })
})
