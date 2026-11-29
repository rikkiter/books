import { test as base, expect, type BrowserContext } from '@playwright/test'

export const pointId = '11111111-1111-4111-8111-111111111111'
export const bookId = '22222222-2222-4222-8222-222222222222'
export const imageId = '33333333-3333-4333-8333-333333333333'
export const reportId = '44444444-4444-4444-8444-444444444444'
const now = '2026-11-28T09:00:00Z'
export const point = {
  id: pointId,
  version: 1,
  name: 'НГТУ, 6 корпус',
  address: 'Новосибирск, проспект Карла Маркса, 20',
  location_description: 'Первый этаж, у читального зала',
  opening_hours: 'Пн–Пт, 09:00–18:00',
  status: 'active',
  landmark: 'Зелёный шкаф справа от входа в читальный зал',
  photo: null,
  created_at: now,
  updated_at: now,
}
const image = {
  id: imageId,
  purpose: 'book_photo',
  url: `/api/v1/images/${imageId}`,
  media_type: 'image/png',
  size_bytes: 300,
  uploaded_at: now,
}
export const book = {
  id: bookId,
  version: 1,
  title: 'Маленький принц',
  author: 'Антуан де Сент-Экзюпери',
  photo: image,
  created_at: now,
  updated_at: now,
}
export const stock = {
  point_id: pointId,
  book_id: bookId,
  quantity: 2,
  version: 1,
  last_verified_at: now,
}
export const report = {
  id: reportId,
  version: 1,
  status: 'pending',
  submitted_by: '55555555-5555-4555-8555-555555555555',
  submitted_at: now,
  submission: { type: 'shelf_photo', point_id: pointId, photo_id: imageId },
  book_snapshot: null,
  point_snapshot: { id: pointId, name: point.name, address: point.address },
  resolution: null,
}
const cover = `<svg xmlns="http://www.w3.org/2000/svg" width="500" height="670" viewBox="0 0 500 670"><rect width="500" height="670" fill="#e9dec4"/><circle cx="340" cy="410" r="175" stroke="#7f8a5d" stroke-width="2" fill="none"/><circle cx="210" cy="480" r="59" fill="#aeb791"/><text x="250" y="85" text-anchor="middle" fill="#3d493a" font-family="Georgia" font-size="20">Антуан де Сент-Экзюпери</text><text x="250" y="215" text-anchor="middle" fill="#3d493a" font-family="Georgia" font-size="57">Маленький</text><text x="250" y="278" text-anchor="middle" fill="#3d493a" font-family="Georgia" font-size="57">принц</text><text x="250" y="620" text-anchor="middle" fill="#3d493a" font-family="Georgia" font-size="13" letter-spacing="5">ИСТОРИИ ВНУТРИ</text></svg>`
export type MockState = {
  role: 'guest' | 'user' | 'admin'
  empty: boolean
  reportAttempts: { key: string | undefined; body: Record<string, unknown> }[]
  failReportOnce: boolean
  conflictOnce: boolean
  refreshes: number
  expired: boolean
  processed: boolean
}

export async function mockApi(context: BrowserContext, state: MockState) {
  // Only the test harness redirects a reserved .test origin to the local Vite server.
  await context.route('https://listai.test/**', async (route) => {
    const url = route.request().url().replace('https://listai.test', 'http://127.0.0.1:4173')
    // Firefox preserves the original Host when route.fetch changes the URL.
    const response = await route.fetch({
      url,
      headers: { ...route.request().headers(), host: new URL(url).host },
    })
    await route.fulfill({ response })
  })
  await context.route('https://yastatic.net/**', async (route) =>
    route.fulfill({
      contentType: 'application/javascript',
      body: route.request().url().includes('sdk-suggest-token')
        ? `window.YaSendSuggestToken=(origin)=>new Promise(resolve=>setTimeout(()=>{window.__testReceiverOrigin=origin;window.__testReceiverHash=location.hash;resolve()},30))`
        : `window.YaAuthSuggest={init:async(params,origin,options)=>{window.__testSdkOptions={params,origin};const button=document.createElement('button');button.textContent='Тестовый вход Яндекса';document.getElementById(options.parentId).append(button);return {status:'ok',handler:()=>new Promise(resolve=>{button.onclick=()=>resolve({access_token:'isolated-provider-token'})})}}}`,
    }),
  )
  await context.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname.replace('/api/v1', '')
    const method = request.method()
    const user = {
      id: '55555555-5555-4555-8555-555555555555',
      display_name: 'Читатель',
      role: state.role === 'admin' ? 'admin' : 'user',
    }
    const json = (body: unknown, status = 200) =>
      route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
    const page = (items: unknown[]) => json({ items: state.empty ? [] : items, next_cursor: null })
    const session = () => ({
      user,
      csrf_token: 'test-session-csrf-token',
      csrf_expires_in: 600,
      expires_in: 900,
      refresh_expires_in: 2592000,
    })
    if (path === '/auth/web/csrf')
      return json({ csrf_token: 'test-session-csrf-token', expires_in: 600 })
    if (path === '/me')
      return state.role === 'guest' || state.expired
        ? json({ code: 'UNAUTHENTICATED', message: 'Нужен вход' }, 401)
        : json(user)
    if (path === '/auth/web/yandex') {
      state.role = 'user'
      return json(session())
    }
    if (path === '/auth/web/refresh') {
      if (state.role === 'guest')
        return json({ code: 'INVALID_REFRESH_TOKEN', message: 'Нужен вход' }, 401)
      state.expired = false
      state.refreshes++
      return json(session())
    }
    if (path === '/auth/web/logout') {
      state.role = 'guest'
      return route.fulfill({ status: 204 })
    }
    if (path === '/points') return page([point])
    if (path === `/points/${pointId}`) return json(point)
    if (path === '/books')
      return page([
        book,
        {
          ...book,
          id: '22222222-2222-4222-8222-222222222223',
          title: 'Джейн Эйр',
          author: 'Шарлотта Бронте',
          photo: { ...image, url: `/api/v1/images/33333333-3333-4333-8333-333333333334` },
        },
      ])
    if (path === `/books/${bookId}`) return json(book)
    if (path.endsWith('/points') && path.startsWith('/books/'))
      return page([
        { point, stock, possible_absence: { pending_reports_count: 1, last_reported_at: now } },
      ])
    if (
      (path === `/points/${pointId}/books` || path === `/admin/points/${pointId}/books`) &&
      method === 'GET'
    )
      return page([
        { book, stock, possible_absence: { pending_reports_count: 1, last_reported_at: now } },
      ])
    if (path === `/points/${pointId}/books/${bookId}`)
      return json({
        book,
        stock,
        possible_absence: { pending_reports_count: 1, last_reported_at: now },
      })
    if (path === '/images' && method === 'POST') return json(image, 201)
    if (path.startsWith('/images/'))
      return route.fulfill({
        contentType: 'image/svg+xml',
        body: path.endsWith('334')
          ? cover
              .replaceAll('#e9dec4', '#d5dece')
              .replace('Маленький', 'Джейн')
              .replace('принц', 'Эйр')
              .replace('Антуан де Сент-Экзюпери', 'Шарлотта Бронте')
          : cover,
      })
    if (path === '/reports' && method === 'POST') {
      expect(request.headers()['x-csrf-token']).toBe('test-session-csrf-token')
      state.reportAttempts.push({
        key: request.headers()['idempotency-key'],
        body: request.postDataJSON(),
      })
      if (state.failReportOnce) {
        state.failReportOnce = false
        return route.abort('failed')
      }
      return json({ ...report, submission: request.postDataJSON() }, 201)
    }
    if (path === '/admin/reports') return page([report])
    if (path === `/admin/reports/${reportId}`)
      return json({
        ...report,
        status: state.processed ? 'processed' : 'pending',
        version: state.conflictOnce ? 1 : 2,
      })
    if (path === `/admin/reports/${reportId}/process`) {
      if (state.conflictOnce) {
        state.conflictOnce = false
        return json({ code: 'VERSION_CONFLICT', message: 'Конфликт версий' }, 409)
      }
      state.processed = true
      return json({ ...report, status: 'processed' })
    }
    return json({ code: 'NOT_FOUND', message: 'Не найдено в тесте' }, 404)
  })
}

export const test = base.extend<{ state: MockState }>({
  state: async ({ context }, provide) => {
    const state: MockState = {
      role: 'guest',
      empty: false,
      reportAttempts: [],
      failReportOnce: false,
      conflictOnce: false,
      refreshes: 0,
      expired: false,
      processed: false,
    }
    await mockApi(context, state)
    await provide(state)
  },
})
export { expect }
