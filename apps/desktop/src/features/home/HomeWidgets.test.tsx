import { fireEvent, render, screen, within } from '@testing-library/react'
import { vi } from 'vitest'

import { NavigationContext } from '../../lib/navigation/navigationValue'
import { HomeWidgets } from './HomeWidgets'

describe('HomeWidgets', () => {
  beforeEach(() => localStorage.clear())

  it('persists visibility and ordering and opens the chosen panel', () => {
    const navigate = vi.fn()
    const view = render(<NavigationContext value={navigate}><HomeWidgets /></NavigationContext>)
    fireEvent.click(screen.getByRole('button', { name: 'Customize widgets' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Calendar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Move Assistant up' }))
    fireEvent.click(screen.getByRole('button', { name: 'Done' }))
    let navigation = screen.getByLabelText('Quick navigation')
    expect(within(navigation).queryByRole('button', { name: /Calendar/ })).not.toBeInTheDocument()
    expect(within(navigation).getAllByRole('button')[0]).toHaveTextContent('Assistant')
    fireEvent.click(within(navigation).getByRole('button', { name: /Assistant/ }))
    expect(navigate).toHaveBeenCalledWith('chat')
    view.unmount()
    render(<HomeWidgets />)
    navigation = screen.getByLabelText('Quick navigation')
    expect(within(navigation).queryByRole('button', { name: /Calendar/ })).not.toBeInTheDocument()
    expect(within(navigation).getAllByRole('button')[0]).toHaveTextContent('Assistant')
    fireEvent.click(screen.getByRole('button', { name: 'Customize widgets' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Calendar' }))
    expect(within(navigation).getByRole('button', { name: /Calendar/ })).toBeInTheDocument()
  })
})
