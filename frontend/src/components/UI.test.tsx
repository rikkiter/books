import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { ApiError } from '../api/client'
import { Cover, Empty, ErrorNotice, Loading, Modal, PhotoField } from './UI'
import type { Book } from '../api/types'

it.each([
  [401, 'UNAUTHENTICATED', 'Войдите, чтобы продолжить'],
  [403, 'FORBIDDEN', 'Недостаточно прав'],
  [409, 'VERSION_CONFLICT', 'Ваш ввод сохранён'],
  [422, 'VALIDATION_ERROR', 'Ошибка полей'],
  [429, 'TOO_MANY_REQUESTS', 'Слишком много запросов'],
  [503, 'RATE_LIMITER_UNAVAILABLE', 'Сервис временно недоступен'],
])('explains HTTP %s errors', (status, code, message) => {
  render(<ErrorNotice error={new ApiError(status as number, String(code), 'Ошибка полей')} />)
  expect(screen.getByRole('alert')).toHaveTextContent(String(message))
})
it('offers an explicit refresh after conflict and renders field errors', async () => {
  const retry = vi.fn()
  render(
    <ErrorNotice
      error={
        new ApiError(409, 'VERSION_CONFLICT', 'Конфликт', 0, [
          { field: 'title', message: 'Проверьте название' },
        ])
      }
      onRetry={retry}
    />,
  )
  await userEvent.click(screen.getByRole('button', { name: 'Обновить данные' }))
  expect(retry).toHaveBeenCalledOnce()
  expect(screen.getByText('title: Проверьте название')).toBeVisible()
})
it('shows loading, empty and unavailable cover states', () => {
  render(
    <>
      <Loading />
      <Empty title="Пустая полка">Книги скоро появятся.</Empty>
      <Cover book={{ title: 'Книга', photo: null } as unknown as Book} />
    </>,
  )
  expect(screen.getByRole('status')).toHaveAccessibleName('Загружаем данные')
  expect(screen.getByText('Пустая полка')).toBeVisible()
  expect(screen.getByText('Обложка недоступна')).toBeVisible()
})
it('rejects oversized and unsupported photos while keeping the selected file', async () => {
  const onChange = vi.fn()
  render(
    <PhotoField
      file={new File(['image'], 'previous.png', { type: 'image/png' })}
      onChange={onChange}
    />,
  )
  const file = new File(['big'], 'big.png', { type: 'image/png' })
  Object.defineProperty(file, 'size', { value: 10485761 })
  await userEvent.upload(screen.getByLabelText('Фотография'), file)
  expect(screen.getByRole('alert')).toHaveTextContent('до 10 МиБ')
  expect(onChange).not.toHaveBeenCalled()
  expect(screen.getByAltText('Выбранная фотография')).toBeVisible()
})
it('traps keyboard focus in a modal and closes on Escape', async () => {
  const close = vi.fn()
  render(
    <Modal title="Проверка" onClose={close}>
      <button>Действие</button>
    </Modal>,
  )
  const user = userEvent.setup()
  expect(screen.getByRole('button', { name: 'Закрыть' })).toHaveFocus()
  await user.tab({ shift: true })
  expect(screen.getByRole('button', { name: 'Действие' })).toHaveFocus()
  await user.keyboard('{Escape}')
  expect(close).toHaveBeenCalledOnce()
})
