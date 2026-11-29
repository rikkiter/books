import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { startOAuth, syncOAuthSession } from './client'
import { loginWithoutSdk, oauthError } from './oauth'
import { webOrigin } from './yandex'

vi.mock('./client', () => ({ startOAuth: vi.fn(), syncOAuthSession: vi.fn() }))

const popup = {
  document: { title: '', body: { textContent: '' } },
  location: { replace: vi.fn() },
  close: vi.fn(),
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.stubGlobal('BroadcastChannel', undefined)
  vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window)
  vi.mocked(startOAuth).mockResolvedValue({
    authorization_url: 'https://oauth.yandex.ru/authorize?state=isolated-state',
    attempt_id: 'a'.repeat(64),
    expires_in: 600,
  })
  vi.mocked(syncOAuthSession).mockResolvedValue(false)
  popup.close.mockClear()
  popup.location.replace.mockClear()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('opens synchronously, validates the session via polling and closes the popup', async () => {
  const controller = new AbortController()
  const pending = loginWithoutSdk(controller.signal)
  expect(window.open).toHaveBeenCalledBefore(vi.mocked(startOAuth))
  await vi.advanceTimersByTimeAsync(0)
  expect(popup.location.replace).toHaveBeenCalledWith(
    'https://oauth.yandex.ru/authorize?state=isolated-state',
  )
  vi.mocked(syncOAuthSession).mockResolvedValue(true)
  await vi.advanceTimersByTimeAsync(2000)
  await pending
  expect(popup.close).toHaveBeenCalledOnce()
  expect(vi.getTimerCount()).toBe(0)
})

it('does not start OAuth when the popup is blocked', async () => {
  vi.mocked(window.open).mockReturnValue(null)
  vi.mocked(startOAuth).mockClear()
  await expect(loginWithoutSdk(new AbortController().signal)).rejects.toThrow(
    'Разрешите открытие окна',
  )
  expect(startOAuth).not.toHaveBeenCalled()
})

it('does not accept a completion from another window and stops polling on cancellation', async () => {
  const controller = new AbortController()
  const pending = loginWithoutSdk(controller.signal)
  const rejected = expect(pending).rejects.toMatchObject({ name: 'AbortError' })
  await vi.advanceTimersByTimeAsync(0)
  vi.mocked(syncOAuthSession).mockClear()
  window.dispatchEvent(
    new MessageEvent('message', {
      origin: webOrigin,
      source: null,
      data: { type: 'listai-oauth', result: 'success', attempt: 'a'.repeat(64) },
    }),
  )
  expect(syncOAuthSession).not.toHaveBeenCalled()
  controller.abort()
  await rejected
  expect(popup.close).toHaveBeenCalledOnce()
  expect(vi.getTimerCount()).toBe(0)
})

it('rejects an authorization URL outside the official endpoint', async () => {
  vi.mocked(startOAuth).mockResolvedValue({
    authorization_url: 'https://foreign.test/authorize',
    attempt_id: 'a'.repeat(64),
    expires_in: 600,
  })
  await expect(loginWithoutSdk(new AbortController().signal)).rejects.toThrow(
    'Сообщите администратору',
  )
  expect(popup.location.replace).not.toHaveBeenCalled()
  expect(popup.close).toHaveBeenCalledOnce()
})

it('expires the login attempt and keeps provider details out of errors', async () => {
  const pending = loginWithoutSdk(new AbortController().signal)
  const rejected = expect(pending).rejects.toThrow('Попытка входа истекла')
  await vi.advanceTimersByTimeAsync(600000)
  await rejected
  expect(oauthError('private-provider-token').message).not.toContain('private-provider-token')
  expect(vi.getTimerCount()).toBe(0)
})
