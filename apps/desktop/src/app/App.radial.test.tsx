import { act, screen, waitFor } from '@testing-library/react'
import { Cog, House } from 'lucide-react'
import { vi } from 'vitest'

import { markBriefOpened } from '../features/brief/firstOfDay'
import { takeChatDraft } from '../lib/chatDraft'
import type { RadialTarget } from '../lib/tauri'
import { renderWithQuery } from '../test/render'
import { App } from './App'
import type { Panel } from './panels'

const radial = vi.hoisted(() => ({ open: null as ((target: RadialTarget) => void) | null }))

vi.mock('../lib/tauri', async (original) => ({
  ...(await original<typeof import('../lib/tauri')>()),
  onRadialOpen: vi.fn(async (onOpen: (target: RadialTarget) => void) => {
    radial.open = onOpen
    return () => {
      radial.open = null
    }
  }),
}))

const panels: Panel[] = [
  { id: 'one', title: 'One', icon: House, Component: () => <p>first panel</p> },
  { id: 'chat', title: 'Chat', icon: Cog, Component: () => <p>chat panel</p> },
]

describe('App and the radial menu (SPEC-P6.1)', () => {
  beforeEach(() => markBriefOpened())

  it('opens the chosen panel and hands the draft to Chat', async () => {
    renderWithQuery(<App panels={panels} />)
    await waitFor(() => expect(radial.open).not.toBeNull())
    act(() => radial.open!({ panel: 'chat', draft: 'Using Notes: ' }))
    expect(await screen.findByText('chat panel')).toBeInTheDocument()
    expect(takeChatDraft()).toBe('Using Notes: ')
  })

  it('ignores a panel it does not have', async () => {
    renderWithQuery(<App panels={panels} />)
    await waitFor(() => expect(radial.open).not.toBeNull())
    act(() => radial.open!({ panel: 'nope', draft: 'x' }))
    expect(screen.getByText('first panel')).toBeInTheDocument()
    expect(takeChatDraft()).toBe('')
  })
})
