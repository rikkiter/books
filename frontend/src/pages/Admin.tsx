import { useRef, useState, type FormEvent } from 'react'
import { Link, Outlet, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { useQueryClient, useQueries } from '@tanstack/react-query'
import { ChevronRight, Plus } from 'lucide-react'
import { ApiError, loadSession, request } from '../api/client'
import { api } from '../api/catalog'
import type {
  Book,
  BookAtPoint,
  ImageInfo,
  Point,
  Report,
  ReportProcess,
  Schema,
} from '../api/types'
import { useAction } from '../hooks/useAction'
import { useExpectedVersion } from '../hooks/useExpectedVersion'
import { useItem, useList } from '../hooks/useData'
import { useLogin, useSession } from '../components/Auth'
import {
  ActionFeedback,
  Badge,
  Button,
  buttonClass,
  Cover,
  Empty,
  ErrorNotice,
  Field,
  Loading,
  Modal,
  More,
  Notice,
  PhotoField,
  PrivateImage,
} from '../components/UI'
import { Back, date, PointContext } from './Reader'
import s from './Pages.module.css'

export const reportTypes: Record<Schema['ReportType'], string> = {
  book_taken: 'Забрали книгу',
  book_brought: 'Принесли книгу',
  book_missing: 'Книги нет',
  new_book: 'Новая книга',
  shelf_photo: 'Фото полки',
}
const conflicted = (error: Error | null) => error instanceof ApiError && error.status === 409
const actionLabel = (action: ReturnType<typeof useAction>, label = 'Сохранить') =>
  action.pending ? 'Сохраняем…' : action.wait ? `Повторить через ${action.wait} с` : label

export function AdminGuard() {
  const { user, loading, error } = useSession()
  const login = useLogin()
  if (loading) return <Loading />
  if (!user)
    return (
      <>
        <Empty
          title="Вход для команды"
          action={<Button onClick={login}>Войти через Яндекс ID</Button>}
        >
          Для управления точками и сообщениями войдите в свой аккаунт.
        </Empty>
        <ErrorNotice
          error={error}
          onRetry={() => {
            void loadSession()
          }}
        />
      </>
    )
  if (user.role !== 'admin')
    return (
      <Empty
        title="Здесь работает команда Листай"
        action={
          <Link className={buttonClass()} to="/">
            К точкам
          </Link>
        }
      >
        У вашего аккаунта нет прав администратора.
      </Empty>
    )
  return <Outlet />
}
export function AdminPoints() {
  const query = useList<Point>('/points')
  const items = query.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <div className={s.toolbar}>
        <h2>Точки и остатки</h2>
        <Link className={buttonClass()} to="/admin/points/new">
          <Plus />
          Добавить точку
        </Link>
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <ErrorNotice
          error={query.error}
          onRetry={() => {
            void query.refetch()
          }}
        />
      ) : !items.length ? (
        <Empty title="Добавьте первую точку">
          Укажите адрес, расположение полки и часы доступа.
        </Empty>
      ) : (
        <>
          <div className={s.tableWrap}>
            <table className={s.table}>
              <thead>
                <tr>
                  <th>Точка</th>
                  <th>Доступ</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                {items.map((point) => (
                  <tr key={point.id}>
                    <td>
                      <strong>{point.name}</strong>
                      <p>{point.address}</p>
                    </td>
                    <td>
                      <Badge closed={point.status !== 'active'}>
                        {point.status === 'active' ? 'Открыта' : 'Временно закрыта'}
                      </Badge>
                    </td>
                    <td>
                      <div className={s.inline}>
                        <Link to={`/admin/points/${point.id}/edit`}>Изменить</Link>
                        <Link to={`/admin/points/${point.id}/inventory`}>Остатки</Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <More query={query} />
        </>
      )}
    </>
  )
}
export function PointEditor() {
  const { pointId } = useParams()
  const point = useItem<Point>(`/points/${pointId}`, !!pointId)
  if (pointId && point.isPending) return <Loading />
  if (pointId && !point.data)
    return (
      <ErrorNotice
        error={point.error}
        onRetry={() => {
          void point.refetch()
        }}
      />
    )
  return <PointForm key={pointId || 'new'} point={point.data} />
}
function PointForm({ point }: { point?: Point }) {
  const baseline = useExpectedVersion<Point>(
    `/points/${point?.id}`,
    point?.version ?? 0,
    (data) => data.version,
  )
  const [name, setName] = useState(point?.name || '')
  const [address, setAddress] = useState(point?.address || '')
  const [location, setLocation] = useState(point?.location_description || '')
  const [hours, setHours] = useState(point?.opening_hours || '')
  const [landmark, setLandmark] = useState(point?.landmark || '')
  const [status, setStatus] = useState<Point['status']>(point?.status || 'active')
  const [file, setFile] = useState<File | null>(null)
  const [removePhoto, setRemovePhoto] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [localError, setLocalError] = useState<Error | null>(null)
  const uploaded = useRef<{ file: File; id: string } | null>(null)
  const action = useAction()
  const query = useQueryClient()
  const navigate = useNavigate()
  const save = () => {
    void action.run(
      {
        name,
        address,
        location,
        hours,
        landmark,
        status,
        file: file?.name,
        removePhoto,
        version: point?.version,
      },
      async () => {
        let photo_id = removePhoto ? null : point?.photo?.id || null
        if (file) {
          if (uploaded.current?.file !== file)
            uploaded.current = { file, id: (await api.upload(file, 'point_photo')).id }
          photo_id = uploaded.current.id
        }
        if (!landmark.trim() && !photo_id) throw new Error('Добавьте фотографию или ориентир.')
        const base = {
          name: name.trim(),
          address: address.trim(),
          location_description: location.trim(),
          opening_hours: hours.trim(),
          status,
        }
        const body: Schema['PointCreateRequest'] = landmark.trim()
          ? { ...base, landmark: landmark.trim(), photo_id }
          : { ...base, landmark: null, photo_id: photo_id! }
        const result = point
          ? await request<Point>(`/admin/points/${point.id}`, {
              method: 'PUT',
              body: { ...body, expected_version: baseline.version },
            })
          : await request<Point>('/admin/points', { method: 'POST', body })
        await query.invalidateQueries()
        navigate(`/admin/points/${result.id}/inventory`)
        return result
      },
    )
    setConfirm(false)
  }
  const submit = (event: FormEvent) => {
    event.preventDefault()
    setLocalError(null)
    if (!landmark.trim() && !file && (!point?.photo || removePhoto)) {
      setLocalError(new Error('Добавьте фотографию точки или ориентир.'))
      return
    }
    if (point?.status === 'active' && status === 'temporarily_closed') setConfirm(true)
    else save()
  }
  return (
    <div className={s.formWrap}>
      <Back to="/admin/points">Точки</Back>
      <h1>{point ? 'Изменить точку' : 'Новая точка'}</h1>
      <br />
      <form onSubmit={submit} className={s.form}>
        <Field label="Название">
          <input
            required
            maxLength={200}
            pattern=".*\S.*"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </Field>
        <Field label="Адрес">
          <input
            required
            maxLength={500}
            pattern=".*\S.*"
            value={address}
            onChange={(e) => setAddress(e.target.value)}
          />
        </Field>
        <Field label="Где находится шкаф">
          <textarea
            required
            maxLength={1000}
            value={location}
            onChange={(e) => setLocation(e.target.value)}
          />
        </Field>
        <Field label="Часы доступа">
          <input
            required
            maxLength={1000}
            pattern=".*\S.*"
            value={hours}
            onChange={(e) => setHours(e.target.value)}
            placeholder="Пн–Пт, 09:00–18:00"
          />
        </Field>
        <Field label="Ориентир" hint="Укажите ориентир или прикрепите фотографию.">
          <textarea
            maxLength={1000}
            value={landmark}
            onChange={(e) => setLandmark(e.target.value)}
          />
        </Field>
        <PhotoField file={file} onChange={setFile} />
        {point?.photo && (
          <label className={s.inline}>
            <input
              type="checkbox"
              checked={removePhoto}
              onChange={(e) => setRemovePhoto(e.target.checked)}
            />
            Удалить текущее фото
          </label>
        )}
        <Field label="Доступ">
          <select value={status} onChange={(e) => setStatus(e.target.value as Point['status'])}>
            <option value="active">Открыта</option>
            <option value="temporarily_closed">Временно закрыта</option>
          </select>
        </Field>
        <ErrorNotice error={localError} />
        <ActionFeedback action={action} onReload={point ? baseline.reload : undefined} />
        <Button disabled={action.pending || !!action.wait || conflicted(action.error)}>
          {actionLabel(action)}
        </Button>
      </form>
      {confirm && (
        <Modal title="Временно закрыть точку?" onClose={() => setConfirm(false)}>
          <p>Читатели увидят, что доступ к полке закрыт.</p>
          <Button onClick={save}>Подтвердить закрытие</Button>
        </Modal>
      )}
    </div>
  )
}
export function AdminBooks() {
  const query = useList<Book>('/books')
  const items = query.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <div className={s.toolbar}>
        <h2>Общий каталог</h2>
        <Link className={buttonClass()} to="/admin/books/new">
          <Plus />
          Добавить книгу
        </Link>
      </div>
      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <ErrorNotice
          error={query.error}
          onRetry={() => {
            void query.refetch()
          }}
        />
      ) : !items.length ? (
        <Empty title="Каталог пока пуст">
          Добавьте книгу или обработайте предложение читателя из очереди сообщений.
        </Empty>
      ) : (
        <>
          <div className={s.tableWrap}>
            <table className={s.table}>
              <thead>
                <tr>
                  <th>Книга</th>
                  <th>Автор</th>
                  <th>Действия</th>
                </tr>
              </thead>
              <tbody>
                {items.map((book) => (
                  <tr key={book.id}>
                    <td>
                      <div className={s.inline}>
                        <div className={s.smallCover}>
                          <Cover book={book} />
                        </div>
                        <strong>{book.title}</strong>
                      </div>
                    </td>
                    <td>{book.author}</td>
                    <td>
                      <Link to={`/admin/books/${book.id}/edit`}>Изменить</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <More query={query} />
        </>
      )}
    </>
  )
}
export function BookEditor() {
  const { bookId } = useParams()
  const book = useItem<Book>(`/books/${bookId}`, !!bookId)
  if (bookId && book.isPending) return <Loading />
  if (bookId && !book.data)
    return (
      <ErrorNotice
        error={book.error}
        onRetry={() => {
          void book.refetch()
        }}
      />
    )
  return <BookForm key={bookId || 'new'} book={book.data} />
}
function BookForm({ book }: { book?: Book }) {
  const baseline = useExpectedVersion<Book>(
    `/books/${book?.id}`,
    book?.version ?? 0,
    (data) => data.version,
  )
  const [title, setTitle] = useState(book?.title || '')
  const [author, setAuthor] = useState(book?.author || '')
  const [file, setFile] = useState<File | null>(null)
  const [confirm, setConfirm] = useState(false)
  const uploaded = useRef<{ file: File; image: ImageInfo } | null>(null)
  const action = useAction()
  const query = useQueryClient()
  const navigate = useNavigate()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    void action.run({ title, author, file: file?.name, version: book?.version }, async () => {
      let photo_id = book?.photo.id
      if (file) {
        if (uploaded.current?.file !== file)
          uploaded.current = { file, image: await api.upload(file, 'book_photo') }
        photo_id = uploaded.current.image.id
      }
      if (!photo_id) throw new Error('Прикрепите фотографию книги.')
      const body: Schema['BookCreateRequest'] = {
        title: title.trim(),
        author: author.trim(),
        photo_id,
      }
      const result = book
        ? await request<Book>(`/admin/books/${book.id}`, {
            method: 'PUT',
            body: { ...body, expected_version: baseline.version },
          })
        : await request<Book>('/admin/books', { method: 'POST', body })
      await query.invalidateQueries()
      navigate('/admin/books')
      return result
    })
  }
  return (
    <div className={s.formWrap}>
      <Back to="/admin/books">Каталог</Back>
      <h1>{book ? 'Изменить книгу' : 'Новая книга в каталоге'}</h1>
      <br />
      <form className={s.form} onSubmit={submit}>
        <Field label="Название">
          <input
            required
            maxLength={500}
            pattern=".*\S.*"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
        </Field>
        <Field label="Автор">
          <input
            required
            maxLength={300}
            pattern=".*\S.*"
            value={author}
            onChange={(e) => setAuthor(e.target.value)}
          />
        </Field>
        <PhotoField required={!book} file={file} onChange={setFile} />
        <p className={s.note}>Описание общее для всех точек. Остатки изменяются отдельно.</p>
        <ActionFeedback action={action} onReload={book ? baseline.reload : undefined} />
        <Button disabled={action.pending || !!action.wait || conflicted(action.error)}>
          {actionLabel(action)}
        </Button>
        {book && (
          <Button type="button" variant="danger" onClick={() => setConfirm(true)}>
            Удалить из каталога
          </Button>
        )}
      </form>
      {confirm && book && (
        <Modal title="Удалить книгу?" onClose={() => setConfirm(false)}>
          <p>
            Удаление возможно, только если на всех точках количество равно нулю. История сообщений
            сохранится.
          </p>
          <ActionFeedback action={action} onReload={baseline.reload} />
          <Button
            variant="danger"
            disabled={action.pending || conflicted(action.error)}
            onClick={() => {
              void action.run({ delete: book.id, version: book.version }, async () => {
                await request<void>(
                  `/admin/books/${book.id}?expected_version=${baseline.version}`,
                  {
                    method: 'DELETE',
                  },
                )
                await query.invalidateQueries()
                navigate('/admin/books')
              })
            }}
          >
            Удалить книгу
          </Button>
        </Modal>
      )}
    </div>
  )
}
export function InventoryPage() {
  const { pointId = '' } = useParams()
  const point = useItem<Point>(`/points/${pointId}`)
  const inventory = useList<BookAtPoint>(`/admin/points/${pointId}/books`)
  const catalog = useList<Book>('/books')
  const [selected, setSelected] = useState('')
  const [saved, setSaved] = useState(false)
  const stock = useItem<BookAtPoint>(`/points/${pointId}/books/${selected}`, !!selected)
  const items = inventory.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <Back to="/admin/points">Точки</Back>
      <h2>Проверка наличия</h2>
      <br />
      {point.data && <PointContext point={point.data} />}
      {point.error && <ErrorNotice error={point.error} />}
      {saved && (
        <p className={s.successSmall} role="status">
          Наличие подтверждено
        </p>
      )}
      <div className={s.sectionHead}>
        <h3>Подтверждённые остатки</h3>
      </div>
      <p className={s.note}>
        Укажите фактическое количество. Ноль убирает книгу с доступной полки, сохраняя описание и
        версию.
      </p>
      <br />
      {inventory.isPending ? (
        <Loading />
      ) : inventory.error ? (
        <ErrorNotice
          error={inventory.error}
          onRetry={() => {
            void inventory.refetch()
          }}
        />
      ) : !items.length ? (
        <Empty title="Остатки ещё не проверены">
          Выберите книгу из каталога ниже и подтвердите её наличие.
        </Empty>
      ) : (
        <>
          <div className={s.tableWrap}>
            <table className={s.table}>
              <thead>
                <tr>
                  <th>Книга</th>
                  <th>Проверено</th>
                  <th>Количество</th>
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <InventoryRow
                    key={`${pointId}:${item.book.id}`}
                    pointId={pointId}
                    book={item.book}
                    stock={item}
                    onSaved={() => setSaved(true)}
                  />
                ))}
              </tbody>
            </table>
          </div>
          <More query={inventory} />
        </>
      )}
      <div className={s.subsection}>
        <h3>Подтвердить другую книгу</h3>
        <Field label="Книга из каталога">
          <select value={selected} onChange={(e) => setSelected(e.target.value)}>
            <option value="">Выберите книгу</option>
            {catalog.data?.pages
              .flatMap((page) => page.items)
              .map((book) => (
                <option value={book.id} key={book.id}>
                  {book.title} — {book.author}
                </option>
              ))}
          </select>
        </Field>
        <More query={catalog} />
        <ErrorNotice error={catalog.error} />
        {selected &&
          (stock.isPending ? (
            <Loading />
          ) : stock.error && !(stock.error instanceof ApiError && stock.error.status === 404) ? (
            <ErrorNotice error={stock.error} />
          ) : (
            <div className={s.tableWrap}>
              <table className={s.table}>
                <tbody>
                  <InventoryRow
                    key={selected}
                    pointId={pointId}
                    book={
                      stock.data?.book ||
                      catalog
                        .data!.pages.flatMap((p) => p.items)
                        .find((book) => book.id === selected)!
                    }
                    stock={stock.data}
                    onSaved={() => {
                      setSelected('')
                      setSaved(true)
                    }}
                  />
                </tbody>
              </table>
            </div>
          ))}
      </div>
    </>
  )
}
function InventoryRow({
  pointId,
  book,
  stock,
  onSaved,
}: {
  pointId: string
  book: Book
  stock?: BookAtPoint
  onSaved: () => void
}) {
  const baseline = useExpectedVersion<BookAtPoint>(
    `/points/${pointId}/books/${book.id}`,
    stock?.stock.version ?? 0,
    (data) => data.stock.version,
  )
  const [quantity, setQuantity] = useState(String(stock?.stock.quantity ?? 0))
  const [confirm, setConfirm] = useState(false)
  const action = useAction()
  const query = useQueryClient()
  const save = () => {
    setConfirm(false)
    void action.run({ book: book.id, quantity, version: stock?.stock.version }, async () => {
      const result = await request<Schema['InventoryState']>(
        `/admin/points/${pointId}/books/${book.id}`,
        {
          method: 'PUT',
          body: { quantity: Number(quantity), expected_version: baseline.version },
        },
      )
      baseline.setVersion(result.version)
      onSaved()
      await query.invalidateQueries()
      return result
    })
  }
  return (
    <tr>
      <td>
        <strong>{book.title}</strong>
        <p>{book.author}</p>
      </td>
      <td>
        {stock ? date(stock.stock.last_verified_at) : 'Ещё не проверено'}
        {stock && stock.possible_absence.pending_reports_count > 0 && (
          <p>Есть сообщение об отсутствии</p>
        )}
      </td>
      <td>
        <form
          onSubmit={(e) => {
            e.preventDefault()
            if (Number(quantity) === 0 && (stock?.stock.quantity || 0) > 0) setConfirm(true)
            else save()
          }}
        >
          <div className={s.inline}>
            <input
              aria-label={`Количество: ${book.title}`}
              type="number"
              min={0}
              step={1}
              max={Number.MAX_SAFE_INTEGER}
              required
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
            />
            <Button disabled={action.pending || !!action.wait || conflicted(action.error)}>
              {actionLabel(action, 'Подтвердить')}
            </Button>
          </div>
        </form>
        <ActionFeedback action={action} onReload={baseline.reload} />
        {confirm && (
          <Modal title="Убрать книгу с полки?" onClose={() => setConfirm(false)}>
            <p>
              Подтвердите, что на этой точке нет ни одного экземпляра. Книга останется в общем
              каталоге.
            </p>
            <Button onClick={save}>Подтвердить нулевой остаток</Button>
          </Modal>
        )}
      </td>
    </tr>
  )
}
export function ReportsPage() {
  const [params, setParams] = useSearchParams()
  const status = params.get('status') === 'processed' ? 'processed' : 'pending'
  const type = params.get('type') || ''
  const pointId = params.get('point_id') || ''
  const bookId = params.get('book_id') || ''
  const query = useList<Report>('/admin/reports', {
    status,
    type,
    point_id: pointId,
    book_id: bookId,
  })
  const points = useList<Point>('/points')
  const books = useList<Book>('/books')
  const items = query.data?.pages.flatMap((page) => page.items) || []
  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next)
  }
  return (
    <>
      <div className={s.toolbar}>
        <h2>Сообщения читателей</h2>
        <Badge>{status === 'pending' ? 'Ждут проверки' : 'Обработанные'}</Badge>
      </div>
      <div className={s.filters}>
        <Field label="Статус">
          <select value={status} onChange={(e) => update('status', e.target.value)}>
            <option value="pending">Ждут проверки</option>
            <option value="processed">Обработанные</option>
          </select>
        </Field>
        <Field label="Тип сообщения">
          <select value={type} onChange={(e) => update('type', e.target.value)}>
            <option value="">Все типы</option>
            {Object.entries(reportTypes).map(([value, label]) => (
              <option value={value} key={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Точка">
          <select value={pointId} onChange={(e) => update('point_id', e.target.value)}>
            <option value="">Все точки</option>
            {points.data?.pages
              .flatMap((p) => p.items)
              .map((point) => (
                <option key={point.id} value={point.id}>
                  {point.name}
                </option>
              ))}
          </select>
        </Field>
        <Field label="Книга">
          <select value={bookId} onChange={(e) => update('book_id', e.target.value)}>
            <option value="">Все книги</option>
            {books.data?.pages
              .flatMap((p) => p.items)
              .map((book) => (
                <option key={book.id} value={book.id}>
                  {book.title}
                </option>
              ))}
          </select>
        </Field>
      </div>
      {points.hasNextPage && (
        <Button
          variant="quiet"
          onClick={() => {
            void points.fetchNextPage()
          }}
        >
          Загрузить ещё точки для фильтра
        </Button>
      )}
      {books.hasNextPage && (
        <Button
          variant="quiet"
          onClick={() => {
            void books.fetchNextPage()
          }}
        >
          Загрузить ещё книги для фильтра
        </Button>
      )}
      <ErrorNotice error={points.error || books.error} />
      {query.isPending ? (
        <Loading />
      ) : query.error ? (
        <ErrorNotice
          error={query.error}
          onRetry={() => {
            void query.refetch()
          }}
        />
      ) : !items.length ? (
        <Empty title="Здесь пока спокойно">
          Сообщений с такими фильтрами нет. Новые отметки читателей появятся здесь.
        </Empty>
      ) : (
        <>
          <div className={s.reportList}>
            {items.map((report) => (
              <Link to={`/admin/reports/${report.id}`} className={s.reportCard} key={report.id}>
                <div>
                  <div className={s.reportMeta}>
                    <Badge>{reportTypes[report.submission.type]}</Badge>
                    <small>{date(report.submitted_at)}</small>
                  </div>
                  <h3>
                    {report.submission.type === 'new_book'
                      ? report.submission.title
                      : report.book_snapshot?.title || 'Проверка полки'}
                  </h3>
                  <p>
                    {report.point_snapshot?.name ||
                      ('point_id' in report.submission
                        ? report.submission.point_id
                        : 'Точка не указана')}
                  </p>
                </div>
                <ChevronRight />
              </Link>
            ))}
          </div>
          <More query={query} />
        </>
      )}
    </>
  )
}
export function ReportPage() {
  const { reportId = '' } = useParams()
  const report = useItem<Report>(`/admin/reports/${reportId}`)
  if (report.isPending) return <Loading />
  if (!report.data)
    return (
      <ErrorNotice
        error={report.error}
        onRetry={() => {
          void report.refetch()
        }}
      />
    )
  return <ReportReview key={reportId} report={report.data} />
}
function ReportReview({ report }: { report: Report }) {
  const baseline = useExpectedVersion<Report>(
    `/admin/reports/${report.id}`,
    report.version,
    (data) => data.version,
  )
  const submission = report.submission
  const pointId = 'point_id' in submission ? submission.point_id : undefined
  const [catalogId, setCatalogId] = useState('book_id' in submission ? submission.book_id : '')
  const [note, setNote] = useState('')
  const [decision, setDecision] = useState<'confirmed' | 'dismissed'>('confirmed')
  const [confirm, setConfirm] = useState(false)
  const [createBook, setCreateBook] = useState(false)
  const createAction = useAction()
  const action = useAction()
  const catalog = useList<Book>('/books')
  const inventory = useList<BookAtPoint>(`/admin/points/${pointId}/books`, {}, !!pointId)
  const point = useItem<Point>(`/points/${pointId}`, !!pointId)
  const [quantities, setQuantities] = useState<Record<string, string>>({})
  const [versions, setVersions] = useState<Record<string, number>>({})
  const [extraIds, setExtraIds] = useState<string[]>([])
  const [addId, setAddId] = useState('')
  const extraStocks = useQueries({
    queries: extraIds.map((id) => ({
      queryKey: ['item', `/points/${pointId}/books/${id}`],
      queryFn: async () => {
        try {
          return await request<BookAtPoint>(`/points/${pointId}/books/${id}`)
        } catch (error) {
          if (error instanceof ApiError && error.status === 404) return null
          throw error
        }
      },
      enabled: !!pointId,
    })),
  })
  const query = useQueryClient()
  const allBooks = catalog.data?.pages.flatMap((page) => page.items) || []
  const existing = inventory.data?.pages.flatMap((page) => page.items) || []
  const rows = [
    ...existing.map((item) => ({
      book: item.book,
      version: item.stock.version,
      quantity: item.stock.quantity,
    })),
    ...extraIds.flatMap((id, index) => {
      if (existing.some((item) => item.book.id === id)) return []
      const book = allBooks.find((item) => item.id === id)
      const stockQuery = extraStocks[index]
      if (!book || !stockQuery?.isSuccess) return []
      return [
        {
          book,
          version: stockQuery.data?.stock.version ?? 0,
          quantity: stockQuery.data?.stock.quantity ?? 0,
        },
      ]
    }),
  ]
  const updates = rows
    .filter((row) => quantities[row.book.id] !== undefined)
    .map((row) => ({
      book_id: row.book.id,
      expected_version: versions[row.book.id] ?? row.version,
      quantity: Number(quantities[row.book.id]),
    }))
  const process = () => {
    setConfirm(false)
    const body: ReportProcess =
      decision === 'dismissed'
        ? { decision, expected_version: baseline.version, note: note.trim() }
        : {
            decision,
            expected_version: baseline.version,
            ...(note.trim() ? { note: note.trim() } : {}),
            ...(submission.type === 'new_book' ? { catalog_book_id: catalogId } : {}),
            inventory_updates: updates,
          }
    void action
      .run(body, (key) =>
        request<Report>(`/admin/reports/${report.id}/process`, {
          method: 'POST',
          body,
          key,
          auth: true,
        }),
      )
      .then((result) => {
        if (result) void query.invalidateQueries()
      })
  }
  return (
    <>
      <Back to="/admin">Очередь сообщений</Back>
      <div className={s.toolbar}>
        <h2>{reportTypes[submission.type]}</h2>
        <Badge>{report.status === 'pending' ? 'Ждёт проверки' : 'Обработано'}</Badge>
      </div>
      <p className={s.note}>Отправлено {date(report.submitted_at)}</p>
      <br />
      {point.data ? (
        <PointContext point={point.data} />
      ) : (
        <Notice>
          Точка: {report.point_snapshot?.name || pointId || 'Не указана в старом сообщении'}
        </Notice>
      )}
      <br />
      <div className={s.twoColumn}>
        <div className={s.panel}>
          <h2>От читателя</h2>
          {'title' in submission && (
            <>
              <h3>{submission.title}</h3>
              <p>{submission.author}</p>
              <br />
            </>
          )}
          {report.book_snapshot && (
            <>
              <h3>{report.book_snapshot.title}</h3>
              <p>{report.book_snapshot.author}</p>
              <br />
            </>
          )}
          {'photo_id' in submission ? (
            <PrivateImage id={submission.photo_id} />
          ) : (
            <Notice>
              Отметка читателя — повод проверить полку. Количество нужно указать по факту.
            </Notice>
          )}
        </div>
        {report.status === 'processed' ? (
          <div className={s.panel}>
            <h2>Результат проверки</h2>
            <Notice>
              {report.resolution?.decision === 'confirmed'
                ? 'Информация подтверждена'
                : 'Сообщение отклонено'}
            </Notice>
            <br />
            <p>{report.resolution?.note}</p>
            {report.resolution && <p>Обработано {date(report.resolution.processed_at)}</p>}
          </div>
        ) : (
          <form
            className={`${s.panel} ${s.form}`}
            onSubmit={(event) => {
              event.preventDefault()
              setConfirm(true)
            }}
          >
            <h2>Проверка и остатки</h2>
            <Field label="Решение">
              <select
                value={decision}
                onChange={(e) => setDecision(e.target.value as typeof decision)}
              >
                <option value="confirmed">Подтвердить информацию</option>
                <option value="dismissed">Отклонить сообщение</option>
              </select>
            </Field>
            {decision === 'confirmed' && (
              <>
                {submission.type === 'new_book' && (
                  <>
                    <Field
                      label="Описание в общем каталоге"
                      hint="Выберите существующую книгу или создайте описание по фотографии."
                    >
                      <select
                        required
                        value={catalogId}
                        onChange={(e) => setCatalogId(e.target.value)}
                      >
                        <option value="">Выберите книгу</option>
                        {allBooks.map((book) => (
                          <option key={book.id} value={book.id}>
                            {book.title} — {book.author}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <More query={catalog} />
                    <Button
                      variant="secondary"
                      type="button"
                      disabled={createAction.pending || !!createAction.wait}
                      onClick={() => setCreateBook(true)}
                    >
                      Создать описание из сообщения
                    </Button>
                    <ActionFeedback action={createAction} />
                  </>
                )}
                <Notice>
                  Отметьте только проверенные книги и укажите абсолютное количество. Оставьте поля
                  неотмеченными, если изменение уже учтено.
                </Notice>
                {inventory.isPending && pointId ? (
                  <Loading />
                ) : (
                  <>
                    {rows.map((row) => (
                      <div className={s.checkRow} key={row.book.id}>
                        <label>
                          <input
                            type="checkbox"
                            checked={quantities[row.book.id] !== undefined}
                            onChange={(e) => {
                              setVersions((values) => ({ ...values, [row.book.id]: row.version }))
                              setQuantities((values) => {
                                const next = { ...values }
                                if (e.target.checked) next[row.book.id] = String(row.quantity)
                                else delete next[row.book.id]
                                return next
                              })
                            }}
                          />
                          {row.book.title}
                        </label>
                        {quantities[row.book.id] !== undefined && (
                          <input
                            aria-label={`Количество: ${row.book.title}`}
                            type="number"
                            required
                            min={0}
                            max={Number.MAX_SAFE_INTEGER}
                            step={1}
                            value={quantities[row.book.id]}
                            onChange={(e) =>
                              setQuantities((values) => ({
                                ...values,
                                [row.book.id]: e.target.value,
                              }))
                            }
                          />
                        )}
                      </div>
                    ))}
                    <More query={inventory} />
                  </>
                )}
                <ErrorNotice
                  error={
                    inventory.error ||
                    catalog.error ||
                    extraStocks.find((item) => item.error)?.error
                  }
                />
                {pointId && (
                  <>
                    <Field label="Добавить книгу к проверке">
                      <select value={addId} onChange={(e) => setAddId(e.target.value)}>
                        <option value="">Выберите из каталога</option>
                        {allBooks
                          .filter(
                            (book) =>
                              !rows.some((row) => row.book.id === book.id) &&
                              !extraIds.includes(book.id),
                          )
                          .map((book) => (
                            <option key={book.id} value={book.id}>
                              {book.title}
                            </option>
                          ))}
                      </select>
                    </Field>
                    <Button
                      type="button"
                      variant="secondary"
                      disabled={!addId}
                      onClick={() => {
                        setExtraIds((values) => [...values, addId])
                        setAddId('')
                      }}
                    >
                      Добавить строку
                    </Button>
                    <More query={catalog} />
                  </>
                )}
              </>
            )}
            <Field
              label={decision === 'dismissed' ? 'Причина отклонения' : 'Комментарий к проверке'}
            >
              <textarea
                maxLength={2000}
                required={decision === 'dismissed'}
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
            </Field>
            <ActionFeedback
              action={action}
              onReload={async () => {
                await baseline.reload()
                const refreshed = await Promise.all(
                  Object.keys(quantities).map(async (bookId) => {
                    try {
                      const latest = await request<BookAtPoint>(
                        `/points/${pointId}/books/${bookId}`,
                      )
                      return [bookId, latest.stock.version] as const
                    } catch (error) {
                      if (error instanceof ApiError && error.status === 404)
                        return [bookId, 0] as const
                      throw error
                    }
                  }),
                )
                setVersions(Object.fromEntries(refreshed))
              }}
            />
            <Button
              disabled={
                action.pending ||
                !!action.wait ||
                conflicted(action.error) ||
                (decision === 'confirmed' &&
                  (!!inventory.error || extraStocks.some((item) => item.isPending || item.error)))
              }
            >
              {actionLabel(action, 'Завершить проверку')}
            </Button>
          </form>
        )}
      </div>
      {confirm && (
        <Modal
          title={decision === 'confirmed' ? 'Завершить проверку?' : 'Отклонить сообщение?'}
          onClose={() => setConfirm(false)}
        >
          <p>
            {decision === 'confirmed'
              ? `Будет обновлено ${updates.length} остатков на этой точке. Сообщение станет обработанным.`
              : 'Сообщение будет обработано без изменения остатков.'}
          </p>
          <Button onClick={process}>Подтвердить решение</Button>
        </Modal>
      )}
      {createBook && submission.type === 'new_book' && (
        <Modal title="Опубликовать описание?" onClose={() => setCreateBook(false)}>
          <p>
            «{submission.title}», {submission.author}. Убедитесь, что описание и фотография верны, а
            дубликата нет. Остатки будут подтверждены отдельно.
          </p>
          <Button
            disabled={createAction.pending}
            onClick={() => {
              void createAction.run({ report: report.id }, async () => {
                const result = await request<Book>('/admin/books', {
                  method: 'POST',
                  body: {
                    title: submission.title,
                    author: submission.author,
                    photo_id: submission.photo_id,
                  } satisfies Schema['BookCreateRequest'],
                })
                setCatalogId(result.id)
                await query.invalidateQueries({ queryKey: ['list', '/books'] })
                setCreateBook(false)
                return result
              })
            }}
          >
            Опубликовать в каталоге
          </Button>
          <ActionFeedback action={createAction} />
        </Modal>
      )}
    </>
  )
}
