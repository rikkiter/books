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
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toBeVisible()
  expect(state.role).toBe('guest')
  await page.getByRole('button', { name: 'Попробовать снова' }).click()
  await expect(page.getByRole('button', { name: 'Тестовый вход Яндекса' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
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

test('fallback stays hidden while SDK loads and after the primary button becomes ready', async ({
  page,
  context,
  state,
}) => {
  void state
  await context.route('https://yastatic.net/**', (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: `window.YaAuthSuggest={init:(params,origin,options)=>new Promise(resolve=>{
      window.__releaseSuggest=()=>{
        const button=document.createElement('button');button.textContent='Основной вход Яндекса';
        document.getElementById(options.parentId).append(button);
        resolve({status:'ok',handler:()=>new Promise(()=>{})});
      }
    })}`,
    }),
  )
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.waitForFunction('typeof window.__releaseSuggest === "function"')
  await expect(page.getByRole('status')).toHaveText('Подключаем Яндекс ID…')
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
  await page.evaluate('window.__releaseSuggest()')
  await expect(page.getByRole('button', { name: 'Основной вход Яндекса' })).toBeVisible()
  await expect(page.getByRole('status')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
})

test('fallback appears after SDK initialization times out', async ({ page, context, state }) => {
  void state
  await page.clock.install()
  await context.route('https://yastatic.net/**', (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: `window.YaAuthSuggest={init:()=>{window.__suggestStarted=true;return new Promise(()=>{})}}`,
    }),
  )
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.waitForFunction('window.__suggestStarted === true')
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
  await page.clock.fastForward(15000)
  await expect(page.getByRole('alert')).toContainText('Яндекс ID не отвечает')
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toBeVisible()
})

test('user cancellation does not reveal fallback', async ({ page, context, state }) => {
  void state
  await context.route('https://yastatic.net/**', (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: `window.YaAuthSuggest={init:async(params,origin,options)=>{
      const button=document.createElement('button');button.textContent='Отменить основной вход';
      document.getElementById(options.parentId).append(button);
      return {status:'ok',handler:()=>new Promise((resolve,reject)=>{button.onclick=()=>reject({code:'close_widget'})})}
    }}`,
    }),
  )
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.getByRole('button', { name: 'Отменить основной вход' }).click()
  await expect(page.getByRole('alert')).toContainText('Окно входа закрыто')
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
})

test('a backend error does not reveal fallback', async ({ page, context, state }) => {
  void state
  await context.route('**/api/v1/auth/web/yandex', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ code: 'RATE_LIMITER_UNAVAILABLE', message: 'Временно недоступно' }),
    }),
  )
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Войти через Яндекс' }).click()
  await page.getByRole('button', { name: 'Тестовый вход Яндекса' }).click()
  await expect(page.getByRole('alert')).toContainText('Сервис временно недоступен')
  await expect(page.getByRole('button', { name: 'Войти на странице Яндекса' })).toHaveCount(0)
})
