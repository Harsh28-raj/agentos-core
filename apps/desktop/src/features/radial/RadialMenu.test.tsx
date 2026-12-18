import { fireEvent, render, screen } from '@testing-library/react'
import { Mail, Search } from 'lucide-react'
import { vi } from 'vitest'

import { RadialMenu } from './RadialMenu'
import type { RadialSlice } from './slices'

const slices: RadialSlice[] = [
  { id: 'search', label: 'Search', icon: Search, target: { panel: 'search' } },
  { id: 'mail', label: 'Mail', icon: Mail, target: { panel: 'mail' } },
  { id: 'ext:notes', label: 'Notes', icon: Search, target: { panel: 'chat', draft: 'Using Notes: ' } },
]

function setup() {
  const props = { onChoose: vi.fn(), onOpenMain: vi.fn(), onClose: vi.fn() }
  render(<RadialMenu slices={slices} {...props} />)
  return props
}

describe('RadialMenu', () => {
  it('shows every slice and the centre button in a menu', () => {
    setup()
    expect(screen.getByRole('menu', { name: 'Radial menu' })).toBeInTheDocument()
    expect(screen.getAllByRole('menuitem')).toHaveLength(4)
    expect(screen.getByRole('menuitem', { name: /Mail/ })).toHaveAttribute('aria-keyshortcuts', '2')
  })

  it('chooses by click and by number key, and opens the main window from the centre', () => {
    const { onChoose, onOpenMain } = setup()
    fireEvent.click(screen.getByRole('menuitem', { name: /Notes/ }))
    expect(onChoose).toHaveBeenLastCalledWith({ panel: 'chat', draft: 'Using Notes: ' })
    fireEvent.keyDown(window, { key: '2' })
    expect(onChoose).toHaveBeenLastCalledWith({ panel: 'mail' })
    fireEvent.keyDown(window, { key: '9' })
    expect(onChoose).toHaveBeenCalledTimes(2)
    fireEvent.click(screen.getByRole('menuitem', { name: /^Open / }))
    expect(onOpenMain).toHaveBeenCalledOnce()
  })

  it('lights a wedge on hover without choosing it', () => {
    const { onChoose } = setup()
    const mail = screen.getByRole('menuitem', { name: 'Mail' })
    fireEvent.pointerEnter(mail)
    expect(mail).toHaveAttribute('data-lit', 'true')
    expect(onChoose).not.toHaveBeenCalled()
    fireEvent.pointerLeave(mail)
    expect(mail).toHaveAttribute('data-lit', 'false')
  })

  it('reveals the original extension-aware wheel and numbers its visible wedges', () => {
    const onChoose = vi.fn()
    const notes = slices.find(({ id }) => id === 'ext:notes')!
    render(<RadialMenu slices={slices.slice(0, 2)} alternateSlices={[notes]}
      onChoose={onChoose} onOpenMain={vi.fn()} onClose={vi.fn()} />)
    expect(screen.queryByRole('menuitem', { name: 'Notes' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('menuitem', { name: 'More shortcuts' }))
    expect(screen.getByRole('menuitem', { name: 'Notes' })).toHaveAttribute('aria-keyshortcuts', '1')
    fireEvent.keyDown(window, { key: '1' })
    expect(onChoose).toHaveBeenCalledWith({ panel: 'chat', draft: 'Using Notes: ' })
    expect(screen.getByRole('menuitem', { name: 'More shortcuts' })).toBeInTheDocument()
  })

  it('moves focus with the arrows (wrapping) and closes on Escape', () => {
    const { onClose } = setup()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    expect(screen.getByRole('menuitem', { name: /Search/ })).toHaveFocus()
    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    expect(screen.getByRole('menuitem', { name: /Notes/ })).toHaveFocus()
    fireEvent.keyDown(window, { key: 'ArrowDown' })
    expect(screen.getByRole('menuitem', { name: /Search/ })).toHaveFocus()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledOnce()
  })
})
