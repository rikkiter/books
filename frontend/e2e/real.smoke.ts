import { execFileSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { test, expect } from '@playwright/test'

test('real frontend, API, database, storage and Caddy complete a shelf cycle', async ({
  page,
  context,
}) => {
  const backend = fileURLToPath(new URL('../../backend', import.meta.url))
  const args = [
    'compose',
    '--env-file',
    '.env.example',
    '-p',
    'listai-frontend-smoke',
    '-f',
    'compose.yaml',
    '-f',
    'compose.smoke.yaml',
    'exec',
    '-T',
    'api',
    'python',
    '-m',
    'tests.frontend_smoke_seed',
  ]
  // The guarded test fixture returns ephemeral credentials directly to process memory.
  const fixture = JSON.parse(execFileSync('docker', args, { cwd: backend, encoding: 'utf8' })) as {
    access: string
    refresh: string
    image: string
  }
  await context.addCookies([
    {
      name: '__Host-listai_access',
      value: fixture.access,
      domain: 'localhost',
      path: '/',
      secure: true,
      httpOnly: true,
      sameSite: 'Lax',
    },
    {
      name: '__Secure-listai_refresh',
      value: fixture.refresh,
      domain: 'localhost',
      path: '/api/v1/auth/web',
      secure: true,
      httpOnly: true,
      sameSite: 'Lax',
    },
  ])
  const suffix = Date.now()
  const title = `Проверка книги ${suffix}`
  await page.goto('/admin/points/new')
  await page.getByLabel('Название', { exact: true }).fill(`Проверка полки ${suffix}`)
  await page.getByLabel('Адрес', { exact: true }).fill('Изолированный тестовый адрес')
  await page.getByLabel('Где находится шкаф').fill('Тестовая полка')
  await page.getByLabel('Часы доступа').fill('Только для теста')
  await page.getByLabel('Ориентир').fill('Тестовый шкаф')
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/points\/.+\/inventory/)
  const pointId = page.url().split('/')[5]!
  await page.goto('/admin/books/new')
  await page.getByLabel('Название', { exact: true }).fill(title)
  await page.getByLabel('Автор', { exact: true }).fill('Тестовый Автор')
  await page.getByLabel('Фотография', { exact: true }).setInputFiles({
    name: 'test-cover.png',
    mimeType: 'image/png',
    buffer: Buffer.from(fixture.image, 'base64'),
  })
  await page.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(page).toHaveURL(/\/admin\/books$/)
  await page.goto(`/admin/points/${pointId}/inventory`)
  await page.getByLabel('Книга из каталога').selectOption({ label: `${title} — Тестовый Автор` })
  await page.getByLabel(`Количество: ${title}`).fill('2')
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click()
  await expect(page.getByText('Наличие подтверждено')).toBeVisible()
  await page.goto(`/points/${pointId}`)
  await page.getByRole('link', { name: new RegExp(title) }).click()
  await expect(page.getByText('2 экз. на полке')).toBeVisible()
  await expect(page.getByAltText(`Обложка книги «${title}»`)).toBeVisible()
  await page.getByRole('button', { name: 'Книги нет', exact: true }).click()
  await page.getByRole('button', { name: 'Подтвердить отметку' }).click()
  await expect(page.getByText('Спасибо, что рассказали')).toBeVisible()
  await page.goto(`/admin?point_id=${pointId}&type=book_missing`)
  await page.getByRole('link', { name: new RegExp(title) }).click()
  await page.getByRole('checkbox', { name: title }).check()
  await page.getByLabel(`Количество: ${title}`).fill('0')
  await page.getByRole('button', { name: 'Завершить проверку' }).click()
  await page.getByRole('button', { name: 'Подтвердить решение' }).click()
  await expect(page.getByRole('heading', { name: 'Результат проверки' })).toBeVisible()
  await page.goto(`/points/${pointId}`)
  await expect(page.getByText('На полке пока нет книг')).toBeVisible()
  await page.goto('/profile')
  await page.getByRole('button', { name: 'Выйти из профиля' }).click()
  await page.getByRole('button', { name: 'Выйти', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Место для читателя' })).toBeVisible()
  expect(
    (await context.cookies()).filter(
      (cookie) => cookie.name.includes('listai_access') || cookie.name.includes('listai_refresh'),
    ),
  ).toHaveLength(0)
})
