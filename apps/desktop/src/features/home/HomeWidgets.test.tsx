/* Home customization works on live cards and preserves the assistant handoff. */
import { fireEvent, screen, within } from '@testing-library/react'
import { vi } from 'vitest'

import { takeChatDraft } from '../../lib/chatDraft'
import { NavigationContext } from '../../lib/navigation/navigationValue'
import { renderWithQuery } from '../../test/render'
import { HomeWidgets } from './HomeWidgets'

describe('HomeWidgets', () => {
  beforeEach(() => localStorage.clear())
  afterEach(() => { takeChatDraft() })

  it('hides and reorders dashboard cards across remount', () => {
    const view = renderWithQuery(<HomeWidgets />)
    fireEvent.click(screen.getByRole('button', { name: 'Customize widgets' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Calendar' }))
    fireEvent.click(screen.getByRole('button', { name: "Move Today's Brief up" }))
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    view.unmount()

    renderWithQuery(<HomeWidgets />)
    const dashboard = within(screen.getByRole('region', { name: 'Dashboard widgets' }))
    expect(dashboard.queryByRole('article', { name: 'Calendar' })).not.toBeInTheDocument()
    expect(dashboard.getAllByRole('article')[0]).toHaveAccessibleName("Today's Brief")
    fireEvent.click(screen.getByRole('button', { name: 'Customize widgets' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Calendar' }))
    expect(dashboard.getByRole('article', { name: 'Calendar' })).toBeInTheDocument()
  })

  it('hands off a typed prompt to Chat as a draft', () => {
    const navigate = vi.fn()
    renderWithQuery(<NavigationContext value={navigate}><HomeWidgets /></NavigationContext>)

    fireEvent.change(screen.getByRole('textbox', { name: 'Ask the assistant' }), {
      target: { value: '  Help plan my week  ' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Open draft in Chat' }))

    expect(navigate).toHaveBeenCalledWith('chat')
    expect(takeChatDraft()).toBe('Help plan my week')
  })
})
