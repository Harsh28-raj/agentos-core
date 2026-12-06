import { act, fireEvent, screen } from '@testing-library/react'
import type { ApiClient, FastAnswer } from 'api-client'
import { vi } from 'vitest'

import { takeChatDraft } from '../../lib/chatDraft'
import { renderWithApi } from '../../test/api'
import { CommandPalette } from './CommandPalette'

const panels = [{ id: 'chat', title: 'Chat' }, { id: 'health', title: 'Health' }]

function fake(answer: FastAnswer) {
  const fast = { parse: vi.fn(async () => answer), openApp: vi.fn(async () => undefined) }
  return { client: { fast } as unknown as ApiClient, fast }
}

describe('CommandPalette', () => {
  beforeEach(() => vi.useFakeTimers({ shouldAdvanceTime: true }))
  afterEach(() => vi.useRealTimers())

  const openAndType = async (text: string) => {
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    fireEvent.change(screen.getByRole('combobox', { name: 'Command' }), { target: { value: text } })
    await act(async () => { await vi.advanceTimersByTimeAsync(150) })
  }

  it('opens with Ctrl+K, lists panels and closes with Escape', () => {
    renderWithApi(<CommandPalette panels={panels} onNavigate={vi.fn()} />, fake({ math: null, apps: [] }).client)
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
    expect(screen.getByRole('dialog', { name: 'Command palette' })).toBeInTheDocument()
    expect(screen.getAllByRole('option').map((o) => o.textContent)).toEqual(['ChatGo to', 'HealthGo to'])
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Escape' })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('shows the math answer first and copies it on Enter', async () => {
    const writeText = vi.fn(async () => undefined)
    Object.assign(navigator, { clipboard: { writeText } })
    const { client, fast } = fake({ math: { expression: '1200*3', display: '3,600' }, apps: [] })
    renderWithApi(<CommandPalette panels={panels} onNavigate={vi.fn()} />, client)
    await openAndType('1,200 * 3')
    expect(await screen.findByText('= 3,600')).toBeInTheDocument()
    expect(fast.parse).toHaveBeenCalledWith('1,200 * 3')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    expect(writeText).toHaveBeenCalledWith('3600')
    expect(await screen.findByRole('status')).toHaveTextContent('Copied 3,600')
  })

  it('opens an app by id with the keyboard', async () => {
    const { client, fast } = fake({ math: null, apps: [{ id: 'a1', name: 'Google Chrome' }, { id: 'a2', name: 'Chromium' }] })
    renderWithApi(<CommandPalette panels={panels} onNavigate={vi.fn()} />, client)
    await openAndType('chrom')
    await screen.findByText('Chromium')
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'ArrowDown' })
    fireEvent.keyDown(screen.getByRole('combobox'), { key: 'Enter' })
    await act(async () => { await vi.advanceTimersByTimeAsync(0) })
    expect(fast.openApp).toHaveBeenCalledWith('a2')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('switches to a matching panel', async () => {
    const onNavigate = vi.fn()
    renderWithApi(<CommandPalette panels={panels} onNavigate={onNavigate} />, fake({ math: null, apps: [] }).client)
    await openAndType('heal')
    fireEvent.click(screen.getByText('Health'))
    expect(onNavigate).toHaveBeenCalledWith('health')
  })

  it('hands anything else to Chat as a draft, without sending it', async () => {
    const onNavigate = vi.fn()
    renderWithApi(<CommandPalette panels={panels} onNavigate={onNavigate} />, fake({ math: null, apps: [] }).client)
    await openAndType('summarise my week')
    fireEvent.click(screen.getByText('Ask the agent: summarise my week'))
    expect(onNavigate).toHaveBeenCalledWith('chat')
    expect(takeChatDraft()).toBe('summarise my week')
    expect(takeChatDraft()).toBe('')
  })
})
