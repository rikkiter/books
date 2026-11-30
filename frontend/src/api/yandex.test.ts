// @vitest-environment-options {"url":"https://listai.test"}
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const scriptUrl =
  'https://yastatic.net/s3/passport-sdk/autofill/v1/sdk-suggest-with-polyfills-latest.js'
let sdk: typeof import('./yandex')

function loaded(init: NonNullable<Window['YaAuthSuggest']>['init']) {
  window.YaAuthSuggest = { init }
  document
    .querySelector<HTMLScriptElement>(`script[src="${scriptUrl}"]`)!
    .dispatchEvent(new Event('load'))
}

beforeEach(async () => {
  vi.resetModules()
  vi.stubEnv('VITE_WEB_ORIGIN', 'https://listai.test')
  vi.stubEnv('VITE_YANDEX_CLIENT_ID', 'isolated-test-client')
  sdk = await import('./yandex')
})

afterEach(() => {
  sdk.resetYandex()
  document.querySelectorAll('script').forEach((script) => script.remove())
  delete window.YaSendSuggestToken
  vi.useRealTimers()
  vi.unstubAllEnvs()
})

describe('Yandex SDK connection', () => {
  it('initializes the official button with the exact origin and helper URI', async () => {
    const handler = vi.fn()
    const init = vi.fn().mockResolvedValue({ status: 'ok', handler })
    const pending = sdk.initYandex('signin', new AbortController().signal)
    loaded(init)
    await expect(pending).resolves.toEqual({ handler })
    expect(init).toHaveBeenCalledWith(
      {
        client_id: 'isolated-test-client',
        response_type: 'token',
        redirect_uri: 'https://listai.test/auth/yandex/token',
      },
      'https://listai.test',
      expect.objectContaining({ view: 'button', parentId: 'signin' }),
    )
    expect(handler).not.toHaveBeenCalled()
  })

  it('reloads a script whose internal initialization failed, leaving the helper intact', async () => {
    const first = sdk.initYandex('signin', new AbortController().signal)
    const failure = { code: 'not_available' }
    loaded(vi.fn().mockRejectedValue(failure))
    await expect(first).rejects.toEqual(failure)
    const staleScript = document.createElement('script')
    staleScript.src = 'https://yastatic.net/s3/passport-static/autofill/1.92.0/client/suggest.js'
    document.head.append(staleScript)
    const helper = document.createElement('script')
    helper.src = 'https://yastatic.net/s3/passport-sdk/autofill/v1/sdk-suggest-token-latest.js'
    document.head.append(helper)
    const receiver = vi.fn()
    window.YaSendSuggestToken = receiver
    sdk.resetYandex()
    expect(window.YaAuthSuggest).toBeUndefined()
    expect(staleScript.isConnected).toBe(false)
    expect(helper.isConnected).toBe(true)
    expect(window.YaSendSuggestToken).toBe(receiver)
    const retry = sdk.initYandex('signin', new AbortController().signal)
    const handler = vi.fn()
    loaded(vi.fn().mockResolvedValue({ status: 'ok', handler }))
    await expect(retry).resolves.toEqual({ handler })
  })

  it('bounds initialization time even after the outer script loads', async () => {
    vi.useFakeTimers()
    const pending = sdk.initYandex('signin', new AbortController().signal)
    loaded(() => new Promise(() => {}))
    const rejected = expect(pending).rejects.toThrow('Яндекс ID не отвечает')
    await vi.advanceTimersByTimeAsync(15000)
    await rejected
  })

  it('cancels an abandoned initialization and permits a fresh attempt', async () => {
    const controller = new AbortController()
    const pending = sdk.initYandex('signin', controller.signal)
    const rejected = expect(pending).rejects.toMatchObject({ name: 'AbortError' })
    controller.abort()
    sdk.resetYandex()
    const retry = sdk.initYandex('signin', new AbortController().signal)
    loaded(vi.fn().mockResolvedValue({ status: 'ok', handler: vi.fn() }))
    await rejected
    await expect(retry).resolves.toHaveProperty('handler')
    expect(document.querySelectorAll(`script[src="${scriptUrl}"]`)).toHaveLength(1)
  })

  it('makes a blocked script retryable', async () => {
    const pending = sdk.initYandex('signin', new AbortController().signal)
    document
      .querySelector<HTMLScriptElement>(`script[src="${scriptUrl}"]`)!
      .dispatchEvent(new Event('error'))
    await expect(pending).rejects.toThrow('Не удалось загрузить Яндекс ID')
    expect(document.querySelector(`script[src="${scriptUrl}"]`)).toBeNull()
    const retry = sdk.initYandex('signin', new AbortController().signal)
    loaded(vi.fn().mockResolvedValue({ status: 'ok', handler: vi.fn() }))
    await expect(retry).resolves.toHaveProperty('handler')
  })

  it('treats a non-ok result as a failed initialization', async () => {
    const pending = sdk.initYandex('signin', new AbortController().signal)
    loaded(vi.fn().mockResolvedValue({ status: 'error', code: 'bad_origin' }))
    await expect(pending).rejects.toMatchObject({ code: 'bad_origin' })
  })
})

describe('safe SDK error messages', () => {
  it('distinguishes user cancellation from technical SDK failures', () => {
    for (const cause of [
      { code: 'close_widget' },
      { code: 'denied' },
      'access_denied',
      new DOMException('cancelled', 'AbortError'),
    ])
      expect(sdk.yandexCancelled(cause)).toBe(true)
    for (const cause of [{ code: 'not_available' }, { code: 'no_cookie' }, new Error('timeout')])
      expect(sdk.yandexCancelled(cause)).toBe(false)
  })

  it('distinguishes connection, cookie, origin and user cancellation errors', () => {
    expect(sdk.yandexAuthError({ code: 'not_available' }, 'connect').message).toContain(
      'Не удалось подключиться',
    )
    expect(
      sdk.yandexAuthError(new DOMException('blocked', 'SecurityError'), 'connect').message,
    ).toContain('cookie')
    expect(sdk.yandexAuthError({ code: 'no_cookie' }, 'connect').message).toContain('cookie')
    expect(sdk.yandexAuthError({ code: 'bad_origin' }, 'connect').message).toContain(
      'адрес сайта не разрешён',
    )
    expect(sdk.yandexAuthError({ code: 'close_widget' }, 'authorize').message).toContain(
      'Окно входа закрыто',
    )
    expect(sdk.yandexAuthError({}, 'authorize').message).toContain('Вход через Яндекс не завершён')
  })

  it('does not expose raw provider errors or tokens', () => {
    const cause = {
      code: 'unexpected',
      access_token: 'sensitive-token',
      message: 'sensitive-detail',
    }
    expect(sdk.yandexAuthError(cause, 'connect').message).not.toMatch(/sensitive/)
    expect(sdk.yandexAuthError(new Error('sensitive-token'), 'authorize').message).not.toMatch(
      /sensitive/,
    )
  })
})
