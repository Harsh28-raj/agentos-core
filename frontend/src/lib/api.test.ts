import { createApiClient } from 'api-client'

import { AUTH_LOGOUT_EVENT, TOKEN_KEY, webClientConfig } from './api'

const BASE = 'https://api.example.com/api/v1'

function setup(token: string | null, status = 200) {
  const storage = { getItem: (key: string) => (key === TOKEN_KEY ? token : null) }
  const events = new EventTarget()
  const logouts = vi.fn()
  events.addEventListener(AUTH_LOGOUT_EVENT, logouts)
  const body = status === 200 ? { id: 'u1', email: 'a@b.co' } : { detail: 'Not authenticated' }
  const fetch = vi.fn<typeof globalThis.fetch>(async () => new Response(JSON.stringify(body), { status }))
  const client = createApiClient({ ...webClientConfig({ baseUrl: BASE, storage, events }), fetch })
  return { client, fetch, logouts }
}

describe('webClientConfig', () => {
  it('sends the stored token to the configured API base', async () => {
    const { client, fetch } = setup('jwt-1')
    await expect(client.auth.getMe()).resolves.toEqual({ id: 'u1', email: 'a@b.co' })
    const [url, init] = fetch.mock.calls[0] ?? []
    expect(url).toBe(`${BASE}/auth/me`)
    expect(new Headers(init?.headers).get('Authorization')).toBe('Bearer jwt-1')
  })

  it('ends the session when a request with a token comes back 401', async () => {
    const { client, logouts } = setup('expired', 401)
    await expect(client.chat.threads()).rejects.toMatchObject({ status: 401, message: 'Not authenticated' })
    expect(logouts).toHaveBeenCalledTimes(1)
  })

  it('does not log out on a failed sign-in', async () => {
    const { client, logouts } = setup('old', 401)
    await expect(client.auth.login('a@b.co', 'wrong')).rejects.toMatchObject({ status: 401 })
    expect(logouts).not.toHaveBeenCalled()
  })

  it('does not log out a visitor who has no token', async () => {
    const { client, fetch, logouts } = setup(null, 401)
    await expect(client.auth.getMe()).rejects.toMatchObject({ status: 401 })
    expect(new Headers(fetch.mock.calls[0]?.[1]?.headers).has('Authorization')).toBe(false)
    expect(logouts).not.toHaveBeenCalled()
  })
})
