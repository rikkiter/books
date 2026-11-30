export const webOrigin = import.meta.env.VITE_WEB_ORIGIN || 'https://listai-dev.duckdns.org'
export const clientId = import.meta.env.VITE_YANDEX_CLIENT_ID || ''
export const redirectUri = `${webOrigin}/auth/yandex/token`

type SuggestResult = {
  status: string
  code?: string
  handler?: () => Promise<{ access_token: string }>
}
declare global {
  interface Window {
    YaAuthSuggest?: {
      init: (
        params: { client_id: string; response_type: string; redirect_uri: string },
        origin: string,
        options: Record<string, string | number>,
      ) => Promise<SuggestResult>
    }
    YaSendSuggestToken?: (origin: string, extra: Record<string, never>) => void | Promise<unknown>
  }
}

const suggestScript =
  'https://yastatic.net/s3/passport-sdk/autofill/v1/sdk-suggest-with-polyfills-latest.js'
const sdkTimeout = 15000
type ScriptFlight = { promise: Promise<void>; cancel: () => void }
const flights = new Map<string, ScriptFlight>()

export class YandexAuthError extends Error {}

function sdkErrorCode(cause: unknown): unknown {
  if (typeof cause === 'string') return cause
  return cause && typeof cause === 'object' && 'code' in cause ? cause.code : undefined
}

export function yandexCancelled(cause: unknown): boolean {
  const code = sdkErrorCode(cause)
  return (
    code === 'close_widget' ||
    code === 'denied' ||
    code === 'access_denied' ||
    !!(cause && typeof cause === 'object' && 'name' in cause && cause.name === 'AbortError')
  )
}

export function yandexAuthError(cause: unknown, phase: 'connect' | 'authorize'): Error {
  if (cause instanceof YandexAuthError) return cause
  const code = sdkErrorCode(cause)
  const securityError =
    cause && typeof cause === 'object' && 'name' in cause && cause.name === 'SecurityError'
  if (securityError || code === 'no_cookie')
    return new YandexAuthError(
      'Яндекс ID не получил доступ к cookie. Проверьте настройки защиты этого сайта в браузере и попробуйте снова.',
    )
  if (code === 'bad_origin')
    return new YandexAuthError(
      'Этот адрес сайта не разрешён в настройках Яндекс ID. Сообщите администратору.',
    )
  if (code === 'close_widget')
    return new YandexAuthError('Окно входа закрыто. Можно попробовать снова.')
  return new YandexAuthError(
    phase === 'connect'
      ? 'Не удалось подключиться к Яндекс ID. Проверьте соединение и блокировку ресурсов Яндекса для этого сайта, затем попробуйте снова.'
      : 'Вход через Яндекс не завершён. Можно попробовать снова.',
  )
}

export function loadScript(src: string) {
  let flight = flights.get(src)
  if (!flight) {
    const script = document.createElement('script')
    script.src = src
    script.async = true
    script.referrerPolicy = 'no-referrer'
    let cancel = () => {}
    const promise = new Promise<void>((resolve, reject) => {
      const cleanup = () => {
        clearTimeout(timer)
        script.onload = null
        script.onerror = null
      }
      const fail = (error: Error) => {
        cleanup()
        script.remove()
        reject(error)
      }
      const timer = window.setTimeout(() => {
        fail(new YandexAuthError('Яндекс ID не отвечает. Попробуйте ещё раз.'))
      }, sdkTimeout)
      cancel = () => {
        fail(new DOMException('Loading cancelled', 'AbortError'))
      }
      script.onload = () => {
        cleanup()
        resolve()
      }
      script.onerror = () => {
        fail(
          new YandexAuthError(
            'Не удалось загрузить Яндекс ID. Проверьте соединение и блокировку ресурсов Яндекса для этого сайта.',
          ),
        )
      }
      document.head.append(script)
    }).catch((error) => {
      // An old cancelled load must not evict a newer retry for the same URL.
      if (flights.get(src) === flight) flights.delete(src)
      throw error
    })
    flight = { promise, cancel }
    flights.set(src, flight)
  }
  return flight.promise
}

export function resetYandex() {
  const flight = flights.get(suggestScript)
  flights.delete(suggestScript)
  flight?.cancel()
  // The bootstrap can load successfully yet retain a rejected internal /version
  // request. Both it and the dynamically loaded client need a fresh execution.
  document.querySelectorAll<HTMLScriptElement>('script[src]').forEach((script) => {
    const url = new URL(script.src)
    if (
      script.src === suggestScript ||
      (url.origin === 'https://yastatic.net' &&
        url.pathname.startsWith('/s3/passport-static/autofill/') &&
        url.pathname.endsWith('/client/suggest.js'))
    )
      script.remove()
  })
  delete window.YaAuthSuggest
}

function waitForInit<T>(result: Promise<T>, signal: AbortSignal): Promise<T> {
  return new Promise((resolve, reject) => {
    const cleanup = () => {
      clearTimeout(timer)
      signal.removeEventListener('abort', abort)
    }
    const abort = () => {
      cleanup()
      reject(new DOMException('Login cancelled', 'AbortError'))
    }
    const timer = window.setTimeout(() => {
      cleanup()
      reject(new YandexAuthError('Яндекс ID не отвечает. Попробуйте ещё раз.'))
    }, sdkTimeout)
    signal.addEventListener('abort', abort, { once: true })
    if (signal.aborted) abort()
    result.then(
      (value) => {
        cleanup()
        resolve(value)
      },
      (error: unknown) => {
        cleanup()
        reject(error)
      },
    )
  })
}

export async function initYandex(parentId: string, signal: AbortSignal) {
  if (!clientId || window.location.origin !== webOrigin || !webOrigin.startsWith('https://'))
    throw new YandexAuthError('Вход через Яндекс пока не настроен для этого адреса.')
  await loadScript(suggestScript)
  signal.throwIfAborted()
  if (!window.YaAuthSuggest) throw new YandexAuthError('Не удалось загрузить Яндекс ID.')
  const result = await waitForInit(
    window.YaAuthSuggest.init(
      { client_id: clientId, response_type: 'token', redirect_uri: redirectUri },
      webOrigin,
      {
        view: 'button',
        parentId,
        buttonView: 'main',
        buttonTheme: 'light',
        buttonSize: 'm',
        buttonBorderRadius: 14,
      },
    ),
    signal,
  )
  if (result.status !== 'ok' || typeof result.handler !== 'function') throw result
  return { handler: result.handler }
}
