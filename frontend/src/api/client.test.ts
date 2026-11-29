import { beforeEach, describe, expect, it, vi } from 'vitest'

const user = { id: 'reader-id', display_name: 'Читатель', role: 'user' }
const csrf = { csrf_token: 'csrf-token', expires_in: 600 }
const webSession = {
  user,
  csrf_token: 'session-csrf',
  csrf_expires_in: 600,
  expires_in: 900,
  refresh_expires_in: 2592000,
}
const json = (value: unknown, status = 200, headers = {}) =>
  new Response(JSON.stringify(value), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
const unauthorized = () => json({ code: 'UNAUTHENTICATED', message: 'Войдите' }, 401)

beforeEach(() => {
  vi.resetModules()
  vi.stubGlobal('BroadcastChannel', undefined)
  Object.defineProperty(navigator, 'locks', {
    configurable: true,
    value: {
      request: vi.fn(async (_name: string, callback: () => Promise<unknown>) => callback()),
    },
  })
})

describe('cookie API client', () => {
  it('checks OAuth cookies via /me and obtains CSRF for the new session before writing', async () => {
    let authenticated = false
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init?: RequestInit) => {
        if (input.endsWith('/csrf'))
          return json({
            ...csrf,
            csrf_token: authenticated ? 'oauth-session-csrf' : 'anonymous-csrf',
          })
        if (input.endsWith('/me')) return authenticated ? json(user) : unauthorized()
        if (input.endsWith('/oauth/start')) {
          expect(init?.credentials).toBe('same-origin')
          expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('anonymous-csrf')
          expect(init?.body).toBeUndefined()
          return json({
            authorization_url: 'https://oauth.yandex.ru/authorize',
            attempt_id: 'a'.repeat(64),
            expires_in: 600,
          })
        }
        expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('oauth-session-csrf')
        return json({ ok: true })
      }),
    )
    const client = await import('./client')
    const signal = new AbortController().signal
    await client.startOAuth(signal)
    expect(await client.syncOAuthSession(signal)).toBe(false)
    expect(client.sessionStore.snapshot().user).toBeNull()
    authenticated = true
    expect(await client.syncOAuthSession(signal)).toBe(true)
    await client.request('/reports', { method: 'POST', body: {} })
    expect(client.sessionStore.snapshot().user).toEqual(user)
  })

  it('does not accept a late OAuth session check after the login was cancelled', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => json(user)),
    )
    const client = await import('./client')
    const controller = new AbortController()
    const pending = client.syncOAuthSession(controller.signal)
    controller.abort()
    await expect(pending).rejects.toMatchObject({ name: 'AbortError' })
    expect(client.sessionStore.snapshot().user).toBeNull()
  })

  it('sends CSRF and same-origin credentials without storing authentication tokens', async () => {
    const fetcher = vi.fn(async (input: string, init?: RequestInit) => {
      if (input.endsWith('/csrf')) return json(csrf)
      if (input.endsWith('/yandex')) return json(webSession)
      expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('session-csrf')
      expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('stable-key')
      expect(init?.credentials).toBe('same-origin')
      return json({ ok: true })
    })
    vi.stubGlobal('fetch', fetcher)
    const client = await import('./client')
    await client.loginWithYandex('provider-token')
    await client.request('/reports', {
      method: 'POST',
      body: { type: 'book_taken' },
      key: 'stable-key',
    })
    expect(client.sessionStore.snapshot().user).toEqual(user)
    expect(JSON.stringify(client.sessionStore.snapshot())).not.toContain('provider-token')
    expect(localStorage.length + sessionStorage.length).toBe(0)
  })

  it('coordinates simultaneous expired requests and retries each only once', async () => {
    let valid = false
    let rotations = 0
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) => {
        if (input.endsWith('/csrf')) return json(csrf)
        if (input.endsWith('/me')) return valid ? json(user) : unauthorized()
        if (input.endsWith('/refresh')) {
          rotations++
          valid = true
          return json(webSession)
        }
        return valid ? json({ ok: true }) : unauthorized()
      }),
    )
    const { request } = await import('./client')
    const result = await Promise.all([
      request('/private', { auth: true }),
      request('/private', { auth: true }),
      request('/private', { auth: true }),
    ])
    expect(result).toEqual([{ ok: true }, { ok: true }, { ok: true }])
    expect(rotations).toBe(1)
    expect(navigator.locks.request).toHaveBeenCalledOnce()
  })

  it('checks /me after a failed rotation that another request completed', async () => {
    let valid = false
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) => {
        if (input.endsWith('/csrf')) return json(csrf)
        if (input.endsWith('/me')) return valid ? json(user) : unauthorized()
        if (input.endsWith('/refresh')) {
          valid = true
          return unauthorized()
        }
        return valid ? json({ ok: true }) : unauthorized()
      }),
    )
    const { request, sessionStore } = await import('./client')
    await expect(request('/private', { auth: true })).resolves.toEqual({ ok: true })
    expect(sessionStore.snapshot().user).toEqual(user)
  })

  it('stops after one unsuccessful refresh and leaves guests unauthenticated', async () => {
    const fetcher = vi.fn(async (input: string) =>
      input.endsWith('/csrf') ? json(csrf) : unauthorized(),
    )
    vi.stubGlobal('fetch', fetcher)
    const client = await import('./client')
    await client.loadSession()
    expect(client.sessionStore.snapshot()).toEqual({ user: null, loading: false, error: null })
    expect(fetcher.mock.calls.filter(([path]) => path.endsWith('/refresh'))).toHaveLength(1)
  })

  it('recovers expired CSRF once and preserves the idempotency key', async () => {
    let submissions = 0
    const fetcher = vi.fn(async (input: string, init?: RequestInit) => {
      if (input.endsWith('/csrf')) return json(csrf)
      expect(new Headers(init?.headers).get('Idempotency-Key')).toBe('same-key')
      submissions++
      return submissions === 1
        ? json({ code: 'CSRF_FAILED', message: 'expired' }, 403)
        : json({ ok: true })
    })
    vi.stubGlobal('fetch', fetcher)
    const { request } = await import('./client')
    await request('/reports', { method: 'POST', body: {}, key: 'same-key' })
    expect(submissions).toBe(2)
    expect(fetcher.mock.calls.filter(([path]) => path.endsWith('/csrf'))).toHaveLength(2)
  })

  it('leaves multipart Content-Type to the browser and exposes Retry-After', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init?: RequestInit) => {
        if (input.endsWith('/csrf')) return json(csrf)
        expect(new Headers(init?.headers).has('Content-Type')).toBe(false)
        expect(init?.body).toBeInstanceOf(FormData)
        return json({ code: 'TOO_MANY_REQUESTS', message: 'Подождите' }, 429, {
          'Retry-After': '12',
        })
      }),
    )
    const { request } = await import('./client')
    await expect(
      request('/images', { method: 'POST', body: new FormData() }),
    ).rejects.toMatchObject({ status: 429, retryAfter: 12 })
  })

  it('logs out with no JSON body and clears in-memory CSRF and user', async () => {
    const fetcher = vi.fn(async (input: string, init?: RequestInit) => {
      if (input.endsWith('/csrf')) return json(csrf)
      if (input.endsWith('/yandex')) return json(webSession)
      expect(init?.body).toBeUndefined()
      expect(new Headers(init?.headers).get('X-CSRF-Token')).toBe('session-csrf')
      return new Response(null, { status: 204 })
    })
    vi.stubGlobal('fetch', fetcher)
    const client = await import('./client')
    await client.loginWithYandex('provider-token')
    await client.logout()
    await client.getCsrf()
    expect(client.sessionStore.snapshot().user).toBeNull()
    expect(fetcher.mock.calls.filter(([path]) => path.endsWith('/csrf'))).toHaveLength(2)
  })
})
