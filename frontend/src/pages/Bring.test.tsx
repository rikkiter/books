import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, expect, it, vi } from 'vitest'
import { BringPage } from './Bring'
import { api } from '../api/catalog'
import { ApiError } from '../api/client'
import type { User } from '../api/types'

const state = vi.hoisted(() => ({ user: null as User | null, login: vi.fn() }))
vi.mock('../components/Auth', () => ({
  useSession: () => ({ user: state.user, loading: false }),
  useLogin: () => state.login,
}))
const pointId = '11111111-1111-4111-8111-111111111111'
const imageId = '33333333-3333-4333-8333-333333333333'
const point = { id: pointId, name: 'Тестовая полка', address: 'Адрес', status: 'active' }
beforeEach(() => {
  state.user = null
  state.login.mockClear()
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(JSON.stringify(point), { headers: { 'Content-Type': 'application/json' } }),
    ),
  )
})
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const tree = () => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/points/${pointId}/bring/new`]}>
        <Routes>
          <Route path="points/:pointId/bring/new" element={<BringPage mode="new" />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  )
  return { ...render(tree()), tree }
}
async function fill() {
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Название книги'), 'Новая история')
  await user.type(screen.getByLabelText('Автор'), 'Имя Автора')
  await user.upload(
    screen.getByLabelText('Фотография'),
    new File(['png'], 'cover.png', { type: 'image/png' }),
  )
  await user.click(screen.getByLabelText('Книга уже на полке'))
  return user
}
it('preserves title, author, file and point across login, then sends mandatory point_id', async () => {
  const report = vi.spyOn(api, 'report').mockResolvedValue({ id: 'report' } as never)
  vi.spyOn(api, 'upload').mockResolvedValue({ id: imageId } as never)
  const view = mount()
  const user = await fill()
  await user.click(screen.getByRole('button', { name: 'Войти и продолжить' }))
  expect(state.login).toHaveBeenCalledOnce()
  expect(report).not.toHaveBeenCalled()
  state.user = { id: 'reader', display_name: 'Читатель', role: 'user' }
  view.rerender(view.tree())
  expect(screen.getByLabelText('Название книги')).toHaveValue('Новая история')
  expect(screen.getByLabelText('Автор')).toHaveValue('Имя Автора')
  expect(screen.getByText('Тестовая полка')).toBeInTheDocument()
  expect(screen.getByLabelText('Фотография')).toBeInTheDocument()
  // An external session store update rerenders this component in the actual application.
  await user.click(screen.getByRole('button', { name: /Войти и продолжить|Отправить на проверку/ }))
  await waitFor(() =>
    expect(report).toHaveBeenCalledWith(
      {
        type: 'new_book',
        point_id: pointId,
        title: 'Новая история',
        author: 'Имя Автора',
        photo_id: imageId,
      },
      expect.any(String),
    ),
  )
})
it('retains form, uploaded photo and idempotency key after a network failure and reauthentication', async () => {
  state.user = { id: 'reader', display_name: 'Читатель', role: 'user' }
  const upload = vi.spyOn(api, 'upload').mockResolvedValue({ id: imageId } as never)
  const report = vi
    .spyOn(api, 'report')
    .mockRejectedValueOnce(new ApiError(0, 'NETWORK_ERROR', 'Нет соединения'))
    .mockResolvedValue({ id: 'report' } as never)
  const view = mount()
  const user = await fill()
  await user.click(screen.getByRole('button', { name: 'Отправить на проверку' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Нет соединения')
  expect(screen.getByLabelText('Название книги')).toHaveValue('Новая история')
  state.user = null
  view.rerender(view.tree())
  state.user = { id: 'reader', display_name: 'Читатель', role: 'user' }
  view.rerender(view.tree())
  await user.click(screen.getByRole('button', { name: 'Отправить на проверку' }))
  await screen.findByText('Спасибо, что делитесь')
  expect(report.mock.calls[0]?.[1]).toBe(report.mock.calls[1]?.[1])
  expect(upload).toHaveBeenCalledOnce()
})
it('requires the photograph and shelf confirmation before submission', async () => {
  state.user = { id: 'reader', display_name: 'Читатель', role: 'user' }
  const report = vi.spyOn(api, 'report')
  mount()
  const user = userEvent.setup()
  await user.type(await screen.findByLabelText('Название книги'), 'Книга')
  await user.type(screen.getByLabelText('Автор'), 'Автор')
  await user.click(screen.getByRole('button', { name: 'Отправить на проверку' }))
  expect(report).not.toHaveBeenCalled()
  expect(screen.getByLabelText('Фотография')).toBeRequired()
  expect(screen.getByLabelText('Книга уже на полке')).toBeRequired()
})
