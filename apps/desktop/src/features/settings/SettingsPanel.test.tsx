import { fireEvent, screen, waitFor } from '@testing-library/react'

import { fakeClient, renderWithApi, settingsView } from '../../test/api'
import { SettingsPanel } from './SettingsPanel'

describe('SettingsPanel', () => {
  it('shows key status and where data lives', async () => {
    const { client } = fakeClient(settingsView({ keys: { groq: 'set', tavily: 'not_set', openai: 'not_set', anthropic: 'unavailable', google: 'not_set' } }))
    renderWithApi(<SettingsPanel />, client)
    expect(await screen.findByText('C:\\Users\\me\\.agentos\\data')).toBeInTheDocument()
    expect(screen.getAllByText('Saved')).toHaveLength(1)
    expect(screen.getByText('Keychain unavailable')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument()
  })

  it('saves a key, clears the field and asks for a restart', async () => {
    const { client, settings } = fakeClient()
    renderWithApi(<SettingsPanel />, client)
    const field = await screen.findByLabelText('Groq API key')
    fireEvent.change(field, { target: { value: 'gsk_secret' } })
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0]!)
    await waitFor(() => expect(settings.setKey).toHaveBeenCalledWith('groq', 'gsk_secret'))
    expect(await screen.findByRole('button', { name: 'Restart now' })).toBeInTheDocument()
    expect(field).toHaveValue('')
  })

  it('sends only changed preferences', async () => {
    const { client, settings } = fakeClient()
    renderWithApi(<SettingsPanel />, client)
    const save = await screen.findByRole('button', { name: 'Save changes' })
    expect(save).toBeDisabled()
    fireEvent.change(screen.getByLabelText('Timezone'), { target: { value: 'Asia/Kolkata' } })
    fireEvent.click(save)
    await waitFor(() => expect(settings.update).toHaveBeenCalledWith({ default_timezone: 'Asia/Kolkata' }))
    expect(await screen.findByRole('button', { name: 'Restart now' })).toBeInTheDocument()
  })

  it('an emptied timezone or model goes back to the default instead of failing', async () => {
    const { client, settings } = fakeClient()
    renderWithApi(<SettingsPanel />, client)
    const save = await screen.findByRole('button', { name: 'Save changes' })
    fireEvent.change(screen.getByLabelText('Timezone'), { target: { value: '  ' } })
    fireEvent.change(screen.getByLabelText('Groq model'), { target: { value: '' } })
    fireEvent.click(save)
    await waitFor(() => expect(settings.update).toHaveBeenCalledWith({ default_timezone: null, groq_model: null }))
  })
})
