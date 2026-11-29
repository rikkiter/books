export const webOrigin = import.meta.env.VITE_WEB_ORIGIN || 'https://listai-dev.duckdns.org'
export const clientId = import.meta.env.VITE_YANDEX_CLIENT_ID || ''
export const redirectUri = `${webOrigin}/auth/yandex/token`

type SuggestResult = { status: string; handler: () => Promise<{ access_token: string }> }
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

const flights = new Map<string, Promise<void>>()
export function loadScript(src: string) {
  let flight = flights.get(src)
  if (!flight) {
    flight = new Promise<void>((resolve, reject) => {
      const script = document.createElement('script')
      script.src = src
      script.async = true
      script.referrerPolicy = 'no-referrer'
      const timer = window.setTimeout(() => {
        script.remove()
        reject(new Error('Яндекс ID не отвечает. Попробуйте ещё раз.'))
      }, 15000)
      script.onload = () => {
        clearTimeout(timer)
        resolve()
      }
      script.onerror = () => {
        clearTimeout(timer)
        script.remove()
        reject(new Error('Не удалось загрузить Яндекс ID.'))
      }
      document.head.append(script)
    }).catch((error) => {
      flights.delete(src)
      throw error
    })
    flights.set(src, flight)
  }
  return flight
}

export async function initYandex(parentId: string) {
  if (!clientId || window.location.origin !== webOrigin || !webOrigin.startsWith('https://'))
    throw new Error('Вход через Яндекс пока не настроен для этого адреса.')
  await loadScript(
    'https://yastatic.net/s3/passport-sdk/autofill/v1/sdk-suggest-with-polyfills-latest.js',
  )
  if (!window.YaAuthSuggest) throw new Error('Не удалось загрузить Яндекс ID.')
  return window.YaAuthSuggest.init(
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
  )
}
