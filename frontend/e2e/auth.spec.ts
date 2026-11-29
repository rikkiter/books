import { test, expect, pointId } from './fixtures'

test('retries internal SDK initialization failure without losing the form or photo', async ({
  page,
  context,
  state,
}) => {
  let scriptLoads = 0
  await context.route('https://yastatic.net/**', async (route) => {
    scriptLoads++
    if (scriptLoads > 1) return route.fallback()
    await route.fulfill({
      contentType: 'application/javascript',
      // The real bootstrap can load successfully but permanently reject init
      // after its own version request fails. No token data may reach the UI.
      body: `window.YaAuthSuggest={init:()=>Promise.reject({code:'not_available',access_token:'sensitive-sdk-value'})}`,
    })
  })
  await page.goto(`/points/${pointId}/bring/new`)
  await page.getByLabel('Название книги').fill('История из Firefox')
  await page.getByLabel('Автор', { exact: true }).fill('Автор истории')
  await page.getByLabel('Фотография', { exact: true }).setInputFiles({
    name: 'cover.png',
    mimeType: 'image/png',
    buffer: Buffer.from('test-only-image'),
  })
  await page.getByLabel('Книга уже на полке').check()
  await page.getByRole('button', { name: 'Войти и продолжить' }).click()
  await expect(page.getByRole('alert')).toContainText('Не удалось подключиться к Яндекс ID')
  await expect(page.getByRole('alert')).not.toContainText('sensitive-sdk-value')
  expect(state.role).toBe('guest')
  await page.getByRole('button', { name: 'Попробовать снова' }).click()
  await page.getByRole('button', { name: 'Тестовый вход Яндекса' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(scriptLoads).toBe(2)
  expect(state.role).toBe('user')
  await expect(page.getByLabel('Название книги')).toHaveValue('История из Firefox')
  expect(
    await page
      .getByLabel('Фотография', { exact: true })
      .evaluate((input: HTMLInputElement) => input.files?.[0]?.name),
  ).toBe('cover.png')
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
})

test('retries a blocked script and recovers after closing and reopening login', async ({
  page,
  context,
  state,
}) => {
  let blocked = true
  await context.route('https://yastatic.net/**', async (route) => {
    if (blocked) {
      blocked = false
      return route.abort('blockedbyclient')
    }
    return route.fallback()
  })
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await expect(page.getByRole('alert')).toContainText('Не удалось загрузить Яндекс ID')
  await page.getByRole('button', { name: 'Попробовать снова' }).click()
  await expect(page.getByRole('button', { name: 'Тестовый вход Яндекса' })).toBeVisible()
  await page.getByRole('button', { name: 'Продолжить просмотр' }).click()
  expect(state.role).toBe('guest')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.getByRole('button', { name: 'Тестовый вход Яндекса' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(state.role).toBe('user')
})
