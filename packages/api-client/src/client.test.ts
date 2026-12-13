import { ApiError, apiBase, createApiClient, readSse } from './index'
import type { StreamEvent } from './types'

function fakeFetch(responses: Response[]) {
  const calls: { url: string; init: RequestInit | undefined }[] = []
  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init })
    const next = responses.shift()
    if (!next) throw new Error('no more responses')
    return next
  }) as typeof fetch
  return { calls, fetchImpl }
}

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

function streamOf(...chunks: string[]): ReadableStream<Uint8Array> {
  const encoder = new TextEncoder()
  return new ReadableStream({
    start(controller) {
      chunks.forEach((chunk) => controller.enqueue(encoder.encode(chunk)))
      controller.close()
    },
  })
}

describe('apiBase', () => {
  it('appends /api/v1 once and strips trailing slashes', () => {
    expect(apiBase('http://127.0.0.1:5000')).toBe('http://127.0.0.1:5000/api/v1')
    expect(apiBase('https://x.dev/api/v1/')).toBe('https://x.dev/api/v1')
  })
})

describe('createApiClient', () => {
  it('sends the injected token and base URL and parses JSON', async () => {
    const { calls, fetchImpl } = fakeFetch([json(200, { threads: [] })])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await expect(client.chat.threads()).resolves.toEqual({ threads: [] })
    expect(calls[0]?.url).toBe('http://h/api/v1/chat/threads')
    expect(new Headers(calls[0]?.init?.headers).get('Authorization')).toBe('Bearer tok')
  })

  it('reads the token on every request (a new token after a restart is used)', async () => {
    let token = 'first'
    const { calls, fetchImpl } = fakeFetch([json(200, {}), json(200, {})])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => token, fetch: fetchImpl })
    await client.system.status()
    token = 'second'
    await client.system.status()
    expect(calls.map((c) => new Headers(c.init?.headers).get('Authorization'))).toEqual(['Bearer first', 'Bearer second'])
  })

  it('starts the desktop Google sign-in with a POST', async () => {
    const { calls, fetchImpl } = fakeFetch([json(200, { url: 'https://accounts.google.com/x', opened: true })])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await expect(client.integrations.googleDesktopStart()).resolves.toEqual({ url: 'https://accounts.google.com/x', opened: true })
    expect(calls[0]?.url).toBe('http://h/api/v1/integrations/google/desktop/start')
    expect(calls[0]?.init?.method).toBe('POST')
  })

  it('asks what a search means and sends its filters', async () => {
    const empty = { available: true, reason: null, results: [] }
    const { calls, fetchImpl } = fakeFetch([json(200, { query: 'invoice' }), json(200, empty), json(200, empty)])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await client.search.understand('invoice pdf & co', true)
    await client.search.files('', { exts: ['pdf', 'docx'], after: 100, before: 200, limit: 10 })
    await client.search.files('notes')
    expect(calls.map((c) => c.url)).toEqual([
      'http://h/api/v1/search/understand?q=invoice%20pdf%20%26%20co&model=true',
      'http://h/api/v1/search/files?q=&limit=10&exts=pdf%2Cdocx&after=100&before=200',
      'http://h/api/v1/search/files?q=notes&limit=50',
    ])
  })

  it('reads the brief card and streams its summary', async () => {
    const frames = ['data: {"type":"text","text":"Hi"}\n\n', 'data: {"type":"done"}\n\n']
    const stream = new Response(streamOf(...frames), { status: 200 })
    const { calls, fetchImpl } = fakeFetch([json(200, { complete: true }), stream])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    expect(await client.brief.card()).toEqual({ complete: true })
    const seen: unknown[] = []
    await client.brief.summary((e) => seen.push(e))
    expect(calls.map((c) => c.url)).toEqual(['http://h/api/v1/brief', 'http://h/api/v1/brief/summary'])
    expect(seen).toEqual([{ type: 'text', text: 'Hi' }, { type: 'done' }])
  })

  it('manages watches and notifications', async () => {
    const empty = () => new Response(null, { status: 204 })
    const { calls, fetchImpl } = fakeFetch([
      json(200, { watches: [] }),
      json(201, { id: 1 }),
      json(200, { id: 1, status: 'stopped' }),
      json(200, { connected: true, suggestions: [] }),
      empty(),
      json(200, { notifications: [] }),
      empty(),
    ])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await client.watches.list()
    await client.watches.create({ kind: 'job', label: 'Stripe', company: 'Stripe' })
    await client.watches.stop(1)
    await client.watches.suggestions()
    await client.watches.dismiss('t1')
    await client.notifications.unread()
    await client.notifications.markRead(7)
    expect(calls.map((c) => `${c.init?.method} ${c.url}`)).toEqual([
      'GET http://h/api/v1/watches',
      'POST http://h/api/v1/watches',
      'POST http://h/api/v1/watches/1/stop',
      'GET http://h/api/v1/watches/suggestions',
      'POST http://h/api/v1/watches/suggestions/dismiss',
      'GET http://h/api/v1/notifications?unread=true',
      'POST http://h/api/v1/notifications/7/read',
    ])
    expect(calls[4]?.init?.body).toBe(JSON.stringify({ thread_id: 't1' }))
  })

  it('asks for the calendar agenda of a day', async () => {
    const { calls, fetchImpl } = fakeFetch([json(200, { connected: false, day: 'tomorrow', events: [], free: [] })])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await client.calendar.agenda('tomorrow')
    expect(calls[0]?.url).toBe('http://h/api/v1/calendar/agenda?day=tomorrow')
  })

  it('asks for the mail digest, the OTP codes and the triage', async () => {
    const { calls, fetchImpl } = fakeFetch([json(200, { connected: true }), json(200, { connected: true, codes: [] }), json(200, { connected: true })])
    const client = createApiClient({ baseUrl: () => 'http://h/api/v1', token: () => 'tok', fetch: fetchImpl })
    await client.mail.digest(12)
    await client.mail.codes()
    await client.mail.triage(24)
    expect(calls.map((c) => c.url)).toEqual([
      'http://h/api/v1/mail/digest?hours=12',
      'http://h/api/v1/mail/codes',
      'http://h/api/v1/mail/triage?hours=24',
    ])
  })

  it('turns FastAPI errors into ApiError with the server message', async () => {
    const { fetchImpl } = fakeFetch([json(409, { detail: 'busy' }), json(422, { detail: [{ msg: 'Value error, bad title' }] })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => null, fetch: fetchImpl })
    await expect(client.chat.history('t')).rejects.toEqual(new ApiError(409, 'busy'))
    await expect(client.chat.renameThread('t', '')).rejects.toMatchObject({ status: 422, message: 'bad title' })
  })

  it('reports a 401 only when a token was sent', async () => {
    const onUnauthorized = vi.fn()
    const { fetchImpl } = fakeFetch([json(401, { detail: 'x' }), json(401, { detail: 'x' })])
    let token: string | null = 'tok'
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => token, onUnauthorized, fetch: fetchImpl })
    await expect(client.auth.getMe()).rejects.toBeInstanceOf(ApiError)
    token = null
    await expect(client.auth.getMe()).rejects.toBeInstanceOf(ApiError)
    expect(onUnauthorized).toHaveBeenCalledOnce()
    expect(onUnauthorized).toHaveBeenCalledWith('/auth/me')
  })

  it('sends FormData without a JSON content type', async () => {
    const { calls, fetchImpl } = fakeFetch([json(200, { message: 'ok', stored_file: null })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => null, fetch: fetchImpl })
    await client.chat.upload(new File(['x'], 'a.txt'))
    expect(calls[0]?.init?.body).toBeInstanceOf(FormData)
    expect(new Headers(calls[0]?.init?.headers).has('Content-Type')).toBe(false)
  })

  it('streams chat events', async () => {
    const body = 'data: {"type":"token","content":"Hi"}\n\ndata: {"type":"done","reply":"Hi","tokens":{"input":1,"output":1,"total":2}}\n\n'
    const { calls, fetchImpl } = fakeFetch([new Response(streamOf(body), { status: 200 })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => 't', fetch: fetchImpl })
    const events: StreamEvent[] = []
    await client.chat.stream('thread', 'hello', (e) => events.push(e))
    expect(events.map((e) => e.type)).toEqual(['token', 'done'])
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({ message: 'hello', thread_id: 'thread' })
  })

  it('sends attachments with a chat message only when there are some', async () => {
    const body = 'data: {"type":"done","reply":"ok","tokens":{"input":1,"output":1,"total":2}}\n\n'
    const { calls, fetchImpl } = fakeFetch([new Response(streamOf(body), { status: 200 })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => 't', fetch: fetchImpl })
    await client.chat.stream('thread', 'what is it?', () => {}, [{ name: 'cat.png', stored_file: 'abc.png' }])
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({
      message: 'what is it?',
      thread_id: 'thread',
      attachments: [{ name: 'cat.png', stored_file: 'abc.png' }],
    })
  })
})

describe('readSse', () => {
  it('handles frames split across chunks, skips malformed frames and flushes the last frame', async () => {
    const seen: unknown[] = []
    await readSse(streamOf('data: {"a":', '1}\n\ndata: not-json\n\n: comment\n\ndata: {"b":2}'), (d) => seen.push(d))
    expect(seen).toEqual([{ a: 1 }, { b: 2 }])
  })
})

describe('settings service', () => {
  it('patches values (null resets) and puts keys without echoing them', async () => {
    const view = { values: {}, effective: {}, keys: {}, first_run_complete: false, restart_required: true }
    const { calls, fetchImpl } = fakeFetch([json(200, view), json(200, { provider: 'groq', status: 'set', restart_required: true })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => 't', fetch: fetchImpl })
    await client.settings.update({ groq_model: 'x', search_folders: null })
    await expect(client.settings.setKey('groq', 'secret')).resolves.toMatchObject({ status: 'set' })
    expect(calls[0]?.init?.method).toBe('PATCH')
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({ values: { groq_model: 'x', search_folders: null } })
    expect(calls[1]?.url).toBe('http://h/settings/keys/groq')
    expect(calls[1]?.init?.method).toBe('PUT')
  })
})

describe('fast service', () => {
  it('parses text and opens an app by id (204, no body)', async () => {
    const answer = { math: { expression: '6*7', display: '42' }, apps: [] }
    const { calls, fetchImpl } = fakeFetch([json(200, answer), new Response(null, { status: 204 })])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => 't', fetch: fetchImpl })
    await expect(client.fast.parse('6*7')).resolves.toEqual(answer)
    await expect(client.fast.openApp('abc123')).resolves.toBeUndefined()
    expect(calls[0]?.url).toBe('http://h/fast/parse')
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ id: 'abc123' })
  })
})

describe('extensions service', () => {
  it('reads the registry, installs with the approval, updates and uninstalls (204)', async () => {
    const view = { id: 'notes' }
    const { calls, fetchImpl } = fakeFetch([
      json(200, { available: true, reason: null, entries: [] }), json(201, view), json(200, view),
      new Response(null, { status: 204 }),
    ])
    const client = createApiClient({ baseUrl: () => 'http://h', token: () => 't', fetch: fetchImpl })
    const approval = { version: '1.0.0', permissions: ['files.read'], full_trust: false }
    await client.extensions.registry(true)
    await expect(client.extensions.install('notes', approval)).resolves.toEqual(view)
    await client.extensions.update('notes', { ...approval, version: '1.1.0' })
    await expect(client.extensions.uninstall('notes')).resolves.toBeUndefined()
    expect(calls.map((c) => `${c.init?.method} ${c.url}`)).toEqual([
      'GET http://h/extensions/registry?refresh=true', 'POST http://h/extensions/install',
      'POST http://h/extensions/notes/update', 'DELETE http://h/extensions/notes',
    ])
    expect(JSON.parse(String(calls[1]?.init?.body))).toEqual({ id: 'notes', ...approval })
  })
})
