import { test, expect, pointId, bookId, reportId } from './fixtures'

test('guest browses point, book, warning and empty catalog', async ({ page, state }) => {
  await page.goto('/')
  await page.getByRole('link', { name: /НГТУ, 6 корпус/ }).click()
  await expect(page.getByText('Первый этаж, у читального зала')).toBeVisible()
  await page.getByRole('link', { name: /Маленький принц/ }).click()
  await expect(page.getByRole('heading', { name: 'Маленький принц' })).toBeVisible()
  await expect(page.getByText(/Книгу могли забрать/)).toBeVisible()
  await page.getByRole('button', { name: 'Забрал книгу' }).click()
  await page.getByRole('button', { name: 'Войти и продолжить' }).click()
  await expect(page.getByRole('dialog', { name: 'Рады видеть вас' })).toBeVisible()
  state.empty = true
  await page.goto('/books')
  await expect(page.getByText('Первые истории ещё впереди')).toBeVisible()
})

test('new book keeps form and point through Yandex SDK login and a failed submission', async ({
  page,
  state,
}) => {
  state.failReportOnce = true
  await page.goto(`/points/${pointId}/bring/new`)
  await page.getByLabel('Название книги').fill('Новая история')
  await page.getByLabel('Автор', { exact: true }).fill('Новый Автор')
  await page.getByLabel('Фотография', { exact: true }).setInputFiles({
    name: 'cover.png',
    mimeType: 'image/png',
    buffer: Buffer.from('test-only-image'),
  })
  await page.getByLabel('Книга уже на полке').check()
  await page.getByRole('button', { name: 'Войти и продолжить' }).click()
  await page.getByRole('button', { name: 'Тестовый вход Яндекса' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByLabel('Название книги')).toHaveValue('Новая история')
  await expect(page.getByText('НГТУ, 6 корпус')).toBeVisible()
  await page.getByRole('button', { name: 'Отправить на проверку' }).click()
  await expect(page.getByRole('alert')).toContainText('Не удалось связаться')
  await page.getByRole('button', { name: 'Отправить на проверку' }).click()
  await expect(page.getByText('Спасибо, что делитесь')).toBeVisible()
  expect(state.reportAttempts).toHaveLength(2)
  expect(state.reportAttempts[0]?.key).toBe(state.reportAttempts[1]?.key)
  expect(state.reportAttempts[1]?.body).toMatchObject({
    type: 'new_book',
    point_id: pointId,
    title: 'Новая история',
  })
  expect(await page.evaluate(() => localStorage.length + sessionStorage.length)).toBe(0)
})

test('reader is denied admin, can report a taken book and log out', async ({ page, state }) => {
  state.role = 'user'
  await page.goto('/admin')
  await expect(page.getByText('У вашего аккаунта нет прав администратора.')).toBeVisible()
  await page.goto(`/points/${pointId}/books/${bookId}`)
  await page.getByRole('button', { name: 'Забрал книгу' }).click()
  await page.getByRole('button', { name: 'Подтвердить отметку' }).click()
  await expect(page.getByText('Спасибо, что рассказали')).toBeVisible()
  await expect(page.getByText('2 экз. на полке')).toBeVisible()
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Выйти из профиля' }).click()
  await page.getByRole('button', { name: 'Выйти', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Место для читателя' })).toBeVisible()
  expect(state.role).toBe('guest')
})

test('admin reviews shelf photo beside quantities and recovers from conflict without losing input', async ({
  page,
  state,
}) => {
  state.role = 'admin'
  state.conflictOnce = true
  await page.goto(`/admin/reports/${reportId}`)
  await expect(page.getByAltText('Фотография из сообщения')).toBeVisible()
  await page.getByRole('checkbox', { name: 'Маленький принц' }).check()
  await page.getByLabel('Количество: Маленький принц').fill('3')
  await page.getByRole('button', { name: 'Завершить проверку' }).click()
  await page.getByRole('button', { name: 'Подтвердить решение' }).click()
  await expect(page.getByRole('alert')).toContainText('Ваш ввод сохранён')
  await page.getByRole('button', { name: 'Обновить данные' }).click()
  await expect(page.getByLabel('Количество: Маленький принц')).toHaveValue('3')
  await page.getByRole('button', { name: 'Завершить проверку' }).click()
  await page.getByRole('button', { name: 'Подтвердить решение' }).click()
  await expect(page.getByRole('heading', { name: 'Результат проверки' })).toBeVisible()
})

test('expired access refreshes once across two tabs', async ({ page, context, state }) => {
  state.role = 'user'
  state.expired = true
  const other = await context.newPage()
  await Promise.all([page.goto('/profile'), other.goto('/profile')])
  await expect(page.getByRole('heading', { name: 'Читатель' })).toBeVisible()
  await expect(other.getByRole('heading', { name: 'Читатель' })).toBeVisible()
  expect(state.refreshes).toBe(1)
})

test('helper page calls the official receiver with the exact origin', async ({ page, state }) => {
  void state
  await page.goto('/auth/yandex/token#isolated-test-fragment')
  await expect
    .poll(() =>
      page.evaluate(
        () => (window as unknown as { __testReceiverOrigin?: string }).__testReceiverOrigin,
      ),
    )
    .toBe('https://listai.test')
  expect(
    await page.evaluate(
      () => (window as unknown as { __testReceiverHash: string }).__testReceiverHash,
    ),
  ).toBe('#isolated-test-fragment')
  await expect(page).toHaveURL('https://listai.test/auth/yandex/token')
})

for (const width of [320, 390, 768, 1440]) {
  test(`responsive reader and admin at ${width}px`, async ({ page, state }) => {
    await page.setViewportSize({ width, height: 900 })
    await page.goto(`/points/${pointId}`)
    await expect(page.getByRole('heading', { name: 'НГТУ, 6 корпус' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    )
    await page.screenshot({ path: `test-results/point-${width}.png`, fullPage: true })
    state.role = 'admin'
    await page.goto(`/admin/reports/${reportId}`)
    await expect(page.getByRole('heading', { name: 'Проверка и остатки' })).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      width,
    )
    await page.screenshot({ path: `test-results/admin-${width}.png`, fullPage: true })
  })
}
