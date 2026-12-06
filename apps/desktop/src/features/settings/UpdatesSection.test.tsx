import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'

import type { UpdateInfo } from '../../lib/tauri'
import { UpdatesSection } from './UpdatesSection'

const available: UpdateInfo = { state: 'available', current: '0.1.0', version: '0.2.0', notes: 'Faster search' }
const noSubscribe = async () => () => {}

function setup(result: UpdateInfo | null, overrides: Partial<Parameters<typeof UpdatesSection>[0]> = {}) {
  const check = vi.fn(async () => result)
  const install = vi.fn(async () => {})
  const confirm = vi.fn(async () => true)
  render(<UpdatesSection check={check} install={install} confirm={confirm} subscribe={noSubscribe} {...overrides} />)
  return { check, install, confirm }
}

describe('UpdatesSection', () => {
  it('says when the build has no updater', async () => {
    setup({ state: 'disabled', current: '0.1.0' })
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    expect(await screen.findByText('Updates are not set up in this build.')).toBeInTheDocument()
  })

  it('says when the version is the newest', async () => {
    setup({ state: 'upToDate', current: '0.1.0' })
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    expect(await screen.findByText('Version 0.1.0 is the newest.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Install and restart' })).not.toBeInTheDocument()
  })

  it('installs an available update only after the user agrees', async () => {
    const { install, confirm } = setup(available)
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    expect(await screen.findByText('Version 0.2.0 is available (you have 0.1.0).')).toBeInTheDocument()
    expect(screen.getByText('Faster search')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Install and restart' }))
    await waitFor(() => expect(install).toHaveBeenCalledTimes(1))
    expect(confirm).toHaveBeenCalledTimes(1)
  })

  it('does nothing when the user declines', async () => {
    const { install } = setup(available, { confirm: vi.fn(async () => false) })
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Install and restart' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Install and restart' })).toBeEnabled())
    expect(install).not.toHaveBeenCalled()
  })

  it('shows why an install failed', async () => {
    setup(available, { install: vi.fn(async () => Promise.reject(new Error('signature mismatch'))) })
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Install and restart' }))
    expect(await screen.findByText('signature mismatch')).toBeInTheDocument()
  })

  it('shows an update the background check found', async () => {
    let announce: (info: UpdateInfo) => void = () => {}
    const subscribe = vi.fn(async (onFound: (info: UpdateInfo) => void) => {
      announce = onFound
      return () => {}
    })
    setup(null, { subscribe })
    await waitFor(() => expect(subscribe).toHaveBeenCalled())
    act(() => announce(available))
    expect(await screen.findByRole('button', { name: 'Install and restart' })).toBeInTheDocument()
  })
})
