import {
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
} from 'react'
import { BookOpen, ImagePlus, LibraryBig, X } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, request } from '../api/client'
import type { Book } from '../api/types'
import s from './UI.module.css'

export const buttonClass = (variant: 'primary' | 'secondary' | 'quiet' | 'danger' = 'primary') =>
  `${s.button} ${variant === 'primary' ? '' : s[variant]}`
export function Button({
  variant = 'primary',
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: 'primary' | 'secondary' | 'quiet' | 'danger'
}) {
  return (
    <button {...props} className={`${buttonClass(variant)} ${props.className || ''}`}>
      {children}
    </button>
  )
}
export function Empty({
  title,
  children,
  action,
}: {
  title: string
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <div className={s.empty}>
      <span className={s.emptyIcon}>
        <LibraryBig />
      </span>
      <h3>{title}</h3>
      <p>{children}</p>
      {action}
    </div>
  )
}
export function Loading() {
  return (
    <div className={s.loading} role="status" aria-label="Загружаем данные">
      <div className={s.skeleton} />
      <div className={s.skeleton} />
    </div>
  )
}
export function ErrorNotice({
  error,
  onRetry,
}: {
  error: Error | null | undefined
  onRetry?: () => void
}) {
  if (!error) return null
  const api = error instanceof ApiError ? error : null
  const message =
    api?.status === 403 && api.code !== 'CSRF_FAILED' && api.code !== 'ORIGIN_NOT_ALLOWED'
      ? 'Недостаточно прав для этого действия.'
      : api?.status === 401
        ? 'Войдите, чтобы продолжить. Заполненные данные сохранены.'
        : api?.code === 'BOOK_IN_USE'
          ? 'Книга ещё есть на точках. Удалить описание можно после того, как положительных остатков не останется.'
          : api?.status === 409
            ? 'Данные уже изменились. Ваш ввод сохранён. Обновите данные и проверьте их перед повторной отправкой.'
            : api?.status === 429
              ? 'Слишком много запросов. Подождите перед повторной отправкой.'
              : api?.status === 503
                ? 'Сервис временно недоступен. Попробуйте чуть позже.'
                : error.message
  return (
    <div className={`${s.notice} ${s.error}`} role="alert">
      <span>{message}</span>
      {api?.details && (
        <ul>
          {api.details.map((item, index) => (
            <li key={index}>
              {item.field}: {item.message}
            </li>
          ))}
        </ul>
      )}
      {onRetry && (
        <Button variant="secondary" type="button" onClick={onRetry}>
          {api?.status === 409 ? 'Обновить данные' : 'Попробовать снова'}
        </Button>
      )}
    </div>
  )
}
export function ActionFeedback({
  action,
  onReload,
}: {
  action: { error: Error | null; reset: () => void }
  onReload?: () => Promise<void>
}) {
  const query = useQueryClient()
  const [reloadError, setReloadError] = useState<Error | null>(null)
  const [loading, setLoading] = useState(false)
  return (
    <>
      <ErrorNotice
        error={reloadError || action.error}
        onRetry={
          !loading && action.error instanceof ApiError && action.error.status === 409
            ? () => {
                setLoading(true)
                setReloadError(null)
                void query
                  .invalidateQueries()
                  .then(async () => {
                    await onReload?.()
                    action.reset()
                  })
                  .catch((error: Error) => setReloadError(error))
                  .finally(() => setLoading(false))
              }
            : undefined
        }
      />
      {loading && <p role="status">Обновляем данные…</p>}
    </>
  )
}
export function Notice({ children, warning = false }: { children: ReactNode; warning?: boolean }) {
  return <div className={`${s.notice} ${warning ? s.warning : ''}`}>{children}</div>
}
export function Badge({ closed = false, children }: { closed?: boolean; children: ReactNode }) {
  return <span className={`${s.badge} ${closed ? s.closed : ''}`}>{children}</span>
}
export function Cover({ book }: { book: Book }) {
  const [failed, setFailed] = useState('')
  return (
    <div className={s.cover}>
      {book.photo?.url && failed !== book.photo.url ? (
        <img
          src={book.photo.url}
          alt={`Обложка книги «${book.title}»`}
          loading="lazy"
          onError={() => setFailed(book.photo.url)}
        />
      ) : (
        <div className={s.coverFallback}>
          <BookOpen />
          <span>{book.title}</span>
          <small>Обложка недоступна</small>
        </div>
      )}
    </div>
  )
}
export function PrivateImage({ id }: { id: string }) {
  const [src, setSrc] = useState('')
  const [error, setError] = useState<Error | null>(null)
  useEffect(() => {
    let active = true
    let url = ''
    request<Blob>(`/images/${id}`, { auth: true })
      .then((blob) => {
        if (active) {
          url = URL.createObjectURL(blob)
          setSrc(url)
        }
      })
      .catch((cause: Error) => {
        if (active) setError(cause)
      })
    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [id])
  if (error) return <ErrorNotice error={error} />
  return src ? <img className={s.image} src={src} alt="Фотография из сообщения" /> : <Loading />
}
export function Field({
  label,
  children,
  hint,
}: {
  label: string
  children: ReactNode
  hint?: string
}) {
  return (
    <label className={s.field}>
      <span>{label}</span>
      {children}
      {hint && <span className={s.hint}>{hint}</span>}
    </label>
  )
}
export function Checkbox({ children, ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className={s.check}>
      <input type="checkbox" {...props} required />
      {children}
    </label>
  )
}
export function PhotoField({
  file,
  onChange,
  required = false,
}: {
  file: File | null
  onChange: (file: File | null) => void
  required?: boolean
}) {
  const [error, setError] = useState('')
  return (
    <div>
      <label className={s.upload}>
        {file ? (
          <FilePreview key={`${file.name}:${file.lastModified}:${file.size}`} file={file} />
        ) : (
          <ImagePlus />
        )}
        <span>
          <strong>{file ? 'Фотография выбрана' : 'Прикрепить фотографию'}</strong>
          <span className={s.hint}>JPEG, PNG или WebP · до 10 МиБ · до 25 Мп</span>
          <input
            aria-label="Фотография"
            type="file"
            accept="image/jpeg,image/png,image/webp"
            required={required && !file}
            onChange={(event) => {
              const selected = event.target.files?.[0] || null
              if (
                selected &&
                (!['image/jpeg', 'image/png', 'image/webp'].includes(selected.type) ||
                  selected.size > 10485760 ||
                  !selected.size)
              ) {
                setError('Выберите JPEG, PNG или WebP размером до 10 МиБ.')
                event.target.value = ''
                return
              }
              setError('')
              onChange(selected)
            }}
          />
        </span>
      </label>
      {error && (
        <div className={`${s.notice} ${s.error}`} role="alert">
          {error}
        </div>
      )}
    </div>
  )
}
function FilePreview({ file }: { file: File }) {
  const [src] = useState(() => URL.createObjectURL(file))
  useEffect(() => () => URL.revokeObjectURL(src), [src])
  return <img src={src} alt="Выбранная фотография" />
}
export function More({
  query,
}: {
  query: { hasNextPage: boolean; isFetchingNextPage: boolean; fetchNextPage: () => unknown }
}) {
  return query.hasNextPage ? (
    <div className={s.loadMore}>
      <Button
        variant="secondary"
        onClick={() => query.fetchNextPage()}
        disabled={query.isFetchingNextPage}
      >
        {query.isFetchingNextPage ? 'Загружаем…' : 'Показать ещё'}
      </Button>
    </div>
  ) : null
}
export function Modal({
  title,
  children,
  onClose,
}: {
  title: string
  children: ReactNode
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  }, [onClose])
  const titleId = useId()
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null
    const bodyOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const first = ref.current?.querySelector<HTMLElement>('button, input, a, [tabindex="0"]')
    first?.focus()
    const keydown = (event: KeyboardEvent) => {
      const dialogs = document.querySelectorAll('[role="dialog"]')
      if (dialogs[dialogs.length - 1] !== ref.current) return
      if (event.key === 'Escape') closeRef.current()
      if (event.key === 'Tab') {
        const items = ref.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled),input:not(:disabled),a[href],iframe,[tabindex="0"]',
        )
        if (!items?.length) return
        const first = items[0]
        const last = items[items.length - 1]
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault()
          last?.focus()
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault()
          first?.focus()
        }
      }
    }
    document.addEventListener('keydown', keydown)
    return () => {
      document.body.style.overflow = bodyOverflow
      document.removeEventListener('keydown', keydown)
      previous?.focus()
    }
  }, [])
  return (
    <div
      className={s.overlay}
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div ref={ref} className={s.modal} role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <button type="button" aria-label="Закрыть" className={s.modalClose} onClick={onClose}>
          <X />
        </button>
        <h2 id={titleId}>{title}</h2>
        <div className={s.modalBody}>{children}</div>
      </div>
    </div>
  )
}
