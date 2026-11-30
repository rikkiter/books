import type { BrowserContext } from '@playwright/test'
import { test, expect, pointId, type MockState } from './fixtures'

test.beforeEach(async ({ context, state }) => {
  void state
  await context.route('https://yastatic.net/**', (route) => route.abort('blockedbyclient'))
})

async function oauthProvider(context: BrowserContext, state: MockState, coop = false) {
  let starts = 0
  await context.route('**/api/v1/auth/web/oauth/start', async (route) => {
    starts++
    expect(route.request().headers()['x-csrf-token']).toBe('test-session-csrf-token')
    await route.fulfill({
      contentType: 'application/json',
      body: JSON.stringify({
        authorization_url: `https://oauth.yandex.ru/authorize?response_type=code&state=${starts}`,
        attempt_id: starts.toString(16).padStart(64, '0'),
        expires_in: 600,
      }),
    })
  })
  await context.route('https://oauth.yandex.ru/**', (route) => {
    const id = new URL(route.request().url()).searchParams.get('state')!
    return route.fulfill({
      contentType: 'text/html; charset=utf-8',
      headers: coop ? { 'Cross-Origin-Opener-Policy': 'same-origin' } : {},
      body: `<a href="https://listai.test/api/v1/auth/web/oauth/callback?state=${id}&code=isolated-code">Разрешить вход</a>
        <a href="https://listai.test/api/v1/auth/web/oauth/callback?state=${id}&error=access_denied">Отменить вход</a>`,
    })
  })
  await context.route('**/api/v1/auth/web/oauth/callback?**', (route) => {
    const params = new URL(route.request().url()).searchParams
    const success = params.has('code')
    if (success) state.role = 'user'
    const attempt = Number(params.get('state')).toString(16).padStart(64, '0')
    // Browser redirects can skip Playwright's routing of subsequent hops. Use a
    // fresh navigation to keep .test entirely isolated; backend tests cover 303.
    const location = `https://listai.test/auth/yandex/complete?attempt=${attempt}&result=${success ? 'success' : 'error'}&code=OAUTH_ACCESS_DENIED`
    return route.fulfill({
      contentType: 'text/html; charset=utf-8',
      body: `<script>location.replace(${JSON.stringify(location)})</script>`,
    })
  })
}

test('SDK blocked: OAuth popup logs in and preserves form, point and photo', async ({
  page,
  context,
  state,
}) => {
  await oauthProvider(context, state)
  const autofill: string[] = []
  context.on('request', (request) => {
    if (new URL(request.url()).hostname === 'autofill.yandex.ru') autofill.push(request.url())
  })
  await page.goto(`/points/${pointId}/bring/new`)
  await page.getByLabel('Название книги').fill('Книга с AdBlock')
  await page.getByLabel('Автор', { exact: true }).fill('Автор')
  await page
    .getByLabel('Фотография', { exact: true })
    .setInputFiles({ name: 'book.png', mimeType: 'image/png', buffer: Buffer.from('test-photo') })
  await page.getByLabel('Книга уже на полке').check()
  await page.getByRole('button', { name: 'Войти и продолжить' }).click()
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить Яндекс ID')
  const popupPromise = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Войти на странице Яндекса' }).click()
  const popup = await popupPromise
  await popup.getByRole('link', { name: 'Разрешить вход' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByLabel('Название книги')).toHaveValue('Книга с AdBlock')
  await expect(page.getByLabel('Автор', { exact: true })).toHaveValue('Автор')
  expect(
    await page
      .getByLabel('Фотография', { exact: true })
      .evaluate((input: HTMLInputElement) => input.files?.[0]?.name),
  ).toBe('book.png')
  await expect(page).toHaveURL(`https://listai.test/points/${pointId}/bring/new`)
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
  expect(autofill).toHaveLength(0)
  expect(state.role).toBe('user')
})

test('cancelled OAuth shows a safe error and permits a fresh attempt', async ({
  page,
  context,
  state,
}) => {
  await oauthProvider(context, state)
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  const firstPopup = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Войти на странице Яндекса' }).click()
  await (await firstPopup).getByRole('link', { name: 'Отменить вход' }).click()
  await expect(
    page.getByRole('alert').filter({ hasText: 'Вход через Яндекс отменён' }),
  ).toBeVisible()
  expect(state.role).toBe('guest')
  const retryPopup = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Войти на странице Яндекса' }).click()
  await (await retryPopup).getByRole('link', { name: 'Разрешить вход' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(state.role).toBe('user')
})

test('OAuth works when opener and BroadcastChannel are unavailable', async ({
  page,
  context,
  state,
}) => {
  await context.addInitScript(() => {
    Object.defineProperty(window, 'BroadcastChannel', { value: undefined })
  })
  await oauthProvider(context, state, true)
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  const popupPromise = page.waitForEvent('popup')
  await page.getByRole('button', { name: 'Войти на странице Яндекса' }).click()
  const popup = await popupPromise
  await expect(popup.getByRole('link', { name: 'Разрешить вход' })).toBeVisible()
  expect(
    await popup.evaluate(() => window.opener === null && typeof BroadcastChannel === 'undefined'),
  ).toBe(true)
  await popup.getByRole('link', { name: 'Разрешить вход' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(state.role).toBe('user')
})

test('blocked popup is explained and a forged completion cannot authorize', async ({
  page,
  context,
  state,
}) => {
  await oauthProvider(context, state)
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.evaluate(() => {
    window.open = () => null
  })
  await page.getByRole('button', { name: 'Войти на странице Яндекса' }).click()
  await expect(
    page.getByRole('alert').filter({ hasText: 'Разрешите открытие окна входа' }),
  ).toBeVisible()
  await page.evaluate(() =>
    window.postMessage(
      { type: 'listai-oauth', result: 'success', attempt: '0'.repeat(64) },
      location.origin,
    ),
  )
  await expect(page.getByRole('dialog')).toBeVisible()
  expect(state.role).toBe('guest')
})
