import { startOAuth, syncOAuthSession } from './client'
import { webOrigin, YandexAuthError } from './yandex'

export const oauthChannel = 'listai-oauth'

export function oauthError(code: unknown): Error {
  if (code === 'OAUTH_ACCESS_DENIED')
    return new YandexAuthError('Вход через Яндекс отменён. Можно попробовать снова.')
  if (code === 'IDENTITY_PROVIDER_UNAVAILABLE')
    return new YandexAuthError(
      'Яндекс ID временно недоступен или вход не настроен. Попробуйте позже.',
    )
  if (code === 'PROVIDER_CLIENT_MISMATCH')
    return new YandexAuthError(
      'Настройки приложения Яндекс ID не совпадают. Сообщите администратору.',
    )
  return new YandexAuthError('Попытка входа истекла или недействительна. Попробуйте снова.')
}

export async function loginWithoutSdk(signal: AbortSignal): Promise<void> {
  // Open synchronously on the user's click, before fetching CSRF/start, so popup
  // blockers can recognize the gesture. The original form and File stay mounted.
  const popup = window.open('about:blank', '_blank', 'popup,width=500,height=700')
  if (!popup)
    throw new YandexAuthError('Разрешите открытие окна входа для этого сайта и попробуйте снова.')
  popup.document.title = 'Вход через Яндекс'
  popup.document.body.textContent = 'Открываем страницу Яндекса…'
  try {
    const attempt = await startOAuth(signal)
    signal.throwIfAborted()
    const url = new URL(attempt.authorization_url)
    if (url.origin !== 'https://oauth.yandex.ru' || url.pathname !== '/authorize')
      throw new YandexAuthError('Не удалось открыть Яндекс ID. Сообщите администратору.')
    await new Promise<void>((resolve, reject) => {
      const channel =
        typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel(oauthChannel) : null
      let checking = false
      let finished = false
      const finish = (error?: Error) => {
        if (finished) return
        finished = true
        clearTimeout(timeout)
        clearInterval(poll)
        signal.removeEventListener('abort', abort)
        window.removeEventListener('message', message)
        channel?.close()
        if (error) reject(error)
        else resolve()
      }
      const check = async () => {
        if (checking || finished) return
        checking = true
        try {
          if (await syncOAuthSession(signal)) finish()
        } catch {
          // A temporary network error must not discard a still-open login.
          if (signal.aborted) abort()
        } finally {
          checking = false
        }
      }
      const receive = (data: unknown) => {
        if (!data || typeof data !== 'object' || !('type' in data) || data.type !== oauthChannel)
          return
        if (!('attempt' in data) || data.attempt !== attempt.attempt_id || !('result' in data))
          return
        if (data.result === 'success') void check() // Verify /me; a message is never proof of login.
        if (data.result === 'error') finish(oauthError('code' in data ? data.code : undefined))
      }
      const message = (event: MessageEvent) => {
        if (event.origin === webOrigin && event.source === popup) receive(event.data)
      }
      const abort = () => finish(new DOMException('Login cancelled', 'AbortError'))
      const timeout = window.setTimeout(
        () => finish(oauthError('OAUTH_STATE_INVALID')),
        attempt.expires_in * 1000,
      )
      // Polling also covers providers/browsers that sever window.opener via COOP.
      const poll = window.setInterval(() => {
        void check()
      }, 2000)
      window.addEventListener('message', message)
      if (channel) channel.onmessage = (event) => receive(event.data)
      signal.addEventListener('abort', abort, { once: true })
      if (signal.aborted) return abort()
      try {
        popup.location.replace(url.href)
      } catch {
        finish(new YandexAuthError('Окно входа закрыто. Можно попробовать снова.'))
      }
    })
  } finally {
    popup.close()
  }
}
