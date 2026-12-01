import { render, screen } from '@testing-library/react'
import type { ApiClient } from 'api-client'

import type { BackendStatus } from '../tauri'
import { ApiProviderView } from './ApiProvider'
import { useApi } from './useApi'

const seen: (ApiClient | null)[] = []

function Probe() {
  const { status, client } = useApi()
  seen.push(client)
  return <p>{`${status?.state ?? 'none'}:${client ? 'client' : 'no-client'}`}</p>
}

const ready = (port: number, token: string): BackendStatus => ({
  state: 'ready',
  baseUrl: `http://127.0.0.1:${port}`,
  token,
})

describe('ApiProviderView', () => {
  beforeEach(() => (seen.length = 0))

  it('has no client until the backend is ready', () => {
    render(<ApiProviderView status={{ state: 'starting' }}><Probe /></ApiProviderView>)
    expect(screen.getByText('starting:no-client')).toBeInTheDocument()
  })

  it('keeps one client across restarts and always uses the latest port and token', async () => {
    const calls: { url: string; auth: string | null }[] = []
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), auth: new Headers(init?.headers).get('Authorization') })
      return new Response('{}', { status: 200 })
    })
    const { rerender } = render(<ApiProviderView status={ready(1111, 'a')}><Probe /></ApiProviderView>)
    const first = seen.at(-1)
    await first?.system.status()

    rerender(<ApiProviderView status={{ state: 'restarting', attempt: 1 }}><Probe /></ApiProviderView>)
    expect(screen.getByText('restarting:no-client')).toBeInTheDocument()

    rerender(<ApiProviderView status={ready(2222, 'b')}><Probe /></ApiProviderView>)
    const second = seen.at(-1)
    expect(second).toBe(first)
    await second?.system.status()
    expect(calls).toEqual([
      { url: 'http://127.0.0.1:1111/api/v1/system/status', auth: 'Bearer a' },
      { url: 'http://127.0.0.1:2222/api/v1/system/status', auth: 'Bearer b' },
    ])
    vi.unstubAllGlobals()
  })
})
