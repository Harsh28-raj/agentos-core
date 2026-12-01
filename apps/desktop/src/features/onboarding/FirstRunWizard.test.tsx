import { fireEvent, screen, waitFor } from '@testing-library/react'

import { fakeClient, renderWithApi, settingsView } from '../../test/api'
import { FirstRunWizard } from './FirstRunWizard'
import { OnboardingGate } from './OnboardingGate'

describe('FirstRunWizard', () => {
  it('saves the key, skips folders, finishes and restarts the backend', async () => {
    const { client, settings } = fakeClient(settingsView({ first_run_complete: false }))
    const restart = vi.fn(async () => {})
    renderWithApi(<FirstRunWizard restart={restart} />, client)

    fireEvent.change(screen.getByLabelText('Groq API key'), { target: { value: 'gsk_x' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save key and continue' }))
    await waitFor(() => expect(settings.setKey).toHaveBeenCalledWith('groq', 'gsk_x'))

    fireEvent.click(await screen.findByRole('button', { name: 'Continue' }))
    expect(settings.update).not.toHaveBeenCalled() // no folders picked

    fireEvent.click(await screen.findByRole('button', { name: /Start using/ }))
    await waitFor(() => expect(settings.completeFirstRun).toHaveBeenCalledOnce())
    await waitFor(() => expect(restart).toHaveBeenCalledOnce())
  })

  it('can be finished without a key and then needs no restart', async () => {
    const { client, settings } = fakeClient(settingsView({ first_run_complete: false }))
    const restart = vi.fn(async () => {})
    renderWithApi(<FirstRunWizard restart={restart} />, client)

    fireEvent.click(screen.getByRole('button', { name: 'Skip for now' }))
    fireEvent.change(screen.getByLabelText('Folder path'), { target: { value: 'C:\\Docs' } })
    fireEvent.keyDown(screen.getByLabelText('Folder path'), { key: 'Enter' })
    fireEvent.click(screen.getByRole('button', { name: 'Continue' }))
    await waitFor(() => expect(settings.update).toHaveBeenCalledWith({ search_folders: ['C:\\Docs'] }))

    expect(await screen.findByText(/Add an AI key any time/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Start using/ }))
    await waitFor(() => expect(settings.completeFirstRun).toHaveBeenCalledOnce())
    expect(restart).not.toHaveBeenCalled()
  })
})

describe('OnboardingGate', () => {
  it('shows the wizard until the first run is complete', async () => {
    const { client } = fakeClient(settingsView({ first_run_complete: false }))
    renderWithApi(<OnboardingGate><p>the app</p></OnboardingGate>, client)
    expect(await screen.findByText(/Welcome to/)).toBeInTheDocument()
    expect(screen.queryByText('the app')).not.toBeInTheDocument()
  })

  it('shows the app once it is complete', async () => {
    const { client } = fakeClient()
    renderWithApi(<OnboardingGate><p>the app</p></OnboardingGate>, client)
    expect(await screen.findByText('the app')).toBeInTheDocument()
  })
})
