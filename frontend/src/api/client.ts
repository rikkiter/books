import type { Schema, User } from './types'

const BASE = '/api/v1'
type SessionState = { user: User | null; loading: boolean; error: Error | null }
let session: SessionState = { user: null, loading: true, error: null }
let csrf: { token: string; until: number } | null = null
let csrfFlight: Promise<string> | null = null
let refreshFlight: Promise<User> | null = null
const listeners = new Set<() => void>()
const channel =
  typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('listai-session') : null

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryAfter = 0,
    public details?: Schema['Error']['details'],
  ) {
    super(message)
  }
}

function publish(user: User | null, error: Error | null = null) {
  session = { user, loading: false, error }
  listeners.forEach((listener) => listener())
}
export const sessionStore = {
  subscribe: (listener: () => void) => {
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
    }
  },
  snapshot: () => session,
}

async function raw<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${BASE}${path}`, {
      ...init,
      credentials: 'same-origin',
      cache: 'no-store',
    })
  } catch {
    throw new ApiError(
      0,
      'NETWORK_ERROR',
      'Не удалось связаться с сервером. Проверьте соединение и повторите.',
    )
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as Partial<Schema['Error']>
    throw new ApiError(
      response.status,
      body.code || 'HTTP_ERROR',
      body.message || 'Не получилось выполнить запрос.',
      Number(response.headers.get('Retry-After')) || 0,
      body.details,
    )
  }
  if (response.status === 204) return undefined as T
  if (!response.headers.get('content-type')?.includes('application/json'))
    return (await response.blob()) as T
  return (await response.json()) as T
}

export async function getCsrf(force = false): Promise<string> {
  if (!force && csrf && csrf.until > Date.now() + 5000) return csrf.token
  if (csrfFlight) return csrfFlight
  csrfFlight = raw<Schema['WebCsrfResponse']>('/auth/web/csrf')
    .then((data) => {
      csrf = { token: data.csrf_token, until: Date.now() + data.expires_in * 1000 }
      return csrf.token
    })
    .finally(() => {
      csrfFlight = null
    })
  return csrfFlight
}

function accept(data: Schema['WebSession']) {
  csrf = { token: data.csrf_token, until: Date.now() + data.csrf_expires_in * 1000 }
  publish(data.user)
  channel?.postMessage('changed')
  return data.user
}

async function checkMe(): Promise<User> {
  const user = await raw<User>('/me')
  publish(user)
  return user
}

async function rotate(): Promise<User> {
  // Check under the browser-wide lock: another tab may have already rotated cookies.
  try {
    return await checkMe()
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error
  }
  try {
    const token = await getCsrf(true)
    return accept(
      await raw<Schema['WebSession']>('/auth/web/refresh', {
        method: 'POST',
        headers: { 'X-CSRF-Token': token },
      }),
    )
  } catch (error) {
    // A response can be lost after a successful rotation. Never clear cookies on failure.
    try {
      return await checkMe()
    } catch (checkError) {
      if (
        checkError instanceof ApiError &&
        checkError.status === 401 &&
        error instanceof ApiError &&
        error.status === 401
      )
        publish(null)
      throw error
    }
  }
}

export function refreshSession(): Promise<User> {
  if (!refreshFlight) {
    refreshFlight = (async (): Promise<User> => {
      if (navigator.locks) return await navigator.locks.request('listai-cookie-rotation', rotate)
      throw new ApiError(
        401,
        'SESSION_LOCK_UNAVAILABLE',
        'Обновите браузер для восстановления сессии.',
      )
    })().finally(() => {
      refreshFlight = null
    })
  }
  return refreshFlight
}

export async function loadSession() {
  try {
    await checkMe()
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      try {
        await refreshSession()
      } catch (refreshError) {
        if (refreshError instanceof ApiError && refreshError.status === 401) publish(null)
        else
          publish(
            session.user,
            refreshError instanceof Error ? refreshError : new Error('Сессия недоступна.'),
          )
      }
    } else publish(session.user, error instanceof Error ? error : new Error('Сессия недоступна.'))
  }
}

channel?.addEventListener('message', (event) => {
  csrf = null
  if (event.data === 'logout') publish(null)
  else if (event.data === 'changed') void loadSession()
})

export async function request<T>(
  path: string,
  options: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
    body?: unknown
    key?: string
    auth?: boolean
    signal?: AbortSignal
  } = {},
): Promise<T> {
  const method = options.method || 'GET'
  const mutate = method !== 'GET'
  const run = async () => {
    const headers = new Headers()
    if (mutate) headers.set('X-CSRF-Token', await getCsrf())
    if (options.key) headers.set('Idempotency-Key', options.key)
    const form = options.body instanceof FormData
    if (options.body !== undefined && !form) headers.set('Content-Type', 'application/json')
    return raw<T>(path, {
      method,
      headers,
      signal: options.signal,
      body:
        options.body === undefined
          ? undefined
          : form
            ? (options.body as FormData)
            : JSON.stringify(options.body),
    })
  }
  try {
    return await run()
  } catch (error) {
    if (error instanceof ApiError && error.status === 401 && (options.auth || mutate)) {
      await refreshSession()
      return run() // One retry only; retains body and Idempotency-Key.
    }
    if (error instanceof ApiError && error.code === 'CSRF_FAILED' && mutate) {
      await getCsrf(true)
      return run()
    }
    throw error
  }
}

export async function loginWithYandex(accessToken: string) {
  const token = await getCsrf()
  return accept(
    await raw<Schema['WebSession']>('/auth/web/yandex', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': token },
      body: JSON.stringify({ access_token: accessToken }),
    }),
  )
}

export async function startOAuth(signal: AbortSignal) {
  const token = await getCsrf(true)
  return raw<Schema['WebOAuthStart']>('/auth/web/oauth/start', {
    method: 'POST',
    headers: { 'X-CSRF-Token': token },
    signal,
  })
}

export async function syncOAuthSession(signal: AbortSignal): Promise<boolean> {
  let user: User
  try {
    user = await raw<User>('/me', { signal })
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return false
    throw error
  }
  signal.throwIfAborted()
  csrf = null // The callback replaced the anonymous context or previous session.
  publish(user)
  channel?.postMessage('changed')
  return true
}

export async function logout() {
  const token = await getCsrf()
  await raw<void>('/auth/web/logout', { method: 'POST', headers: { 'X-CSRF-Token': token } })
  csrf = null
  publish(null)
  channel?.postMessage('logout')
}

export function queryString(filters: Record<string, string | number | boolean | undefined | null>) {
  const params = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  })
  return params.size ? `?${params}` : ''
}
