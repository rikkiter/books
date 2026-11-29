import { useRef, useState, type FormEvent } from 'react'
import { Link, NavLink, useParams, useSearchParams } from 'react-router-dom'
import { CheckCircle2, ChevronRight, Plus } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { api } from '../api/catalog'
import type { Book, ImageInfo, Point, ReportCreate } from '../api/types'
import { useAction } from '../hooks/useAction'
import { useItem, useList } from '../hooks/useData'
import { useLogin, useSession } from '../components/Auth'
import {
  ActionFeedback,
  Button,
  buttonClass,
  Checkbox,
  Cover,
  Empty,
  Field,
  Loading,
  ErrorNotice,
  More,
  Notice,
  PhotoField,
} from '../components/UI'
import { Back, PointContext } from './Reader'
import s from './Pages.module.css'

function Submitted({ pointId }: { pointId: string }) {
  return (
    <div className={s.success}>
      <CheckCircle2 />
      <h1>Спасибо, что делитесь</h1>
      <p>
        Сообщение отправлено на проверку. Администратор проверит полку и обновит каталог и
        количество книг.
      </p>
      <Link to={`/points/${pointId}`} className={buttonClass()}>
        Вернуться к полке
      </Link>
    </div>
  )
}
export function BringPage({ mode = 'existing' }: { mode?: 'existing' | 'new' | 'photo' }) {
  const { pointId = '' } = useParams()
  const point = useItem<Point>(`/points/${pointId}`)
  if (point.isPending) return <Loading />
  if (!point.data)
    return (
      <ErrorNotice
        error={point.error}
        onRetry={() => {
          void point.refetch()
        }}
      />
    )
  return (
    <div className={s.formWrap}>
      <Back to={`/points/${pointId}`}>К полке</Back>
      <h1>{mode === 'photo' ? 'Фото полки' : 'Принёс книгу'}</h1>
      <p className={s.subtitle}>
        {mode === 'photo'
          ? 'Помогите нам сверить книги на полке. Фотография будет видна только вам и команде Листай.'
          : 'Уже оставили книгу на полке? Расскажите нам, и после проверки она появится в наличии.'}
      </p>
      <PointContext point={point.data} />
      {mode !== 'photo' && (
        <nav className={s.tabs} aria-label="Добавление книги">
          <NavLink to={`/points/${pointId}/bring`} end>
            Из каталога
          </NavLink>
          <NavLink to={`/points/${pointId}/bring/new`}>
            <Plus width={16} /> Новая книга
          </NavLink>
        </nav>
      )}
      {mode === 'existing' ? (
        <ExistingBook pointId={pointId} />
      ) : (
        <NewReport key={`${pointId}:${mode}`} pointId={pointId} mode={mode} />
      )}
    </div>
  )
}
function ExistingBook({ pointId }: { pointId: string }) {
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('book')
  const books = useList<Book>('/books')
  const selected = useItem<Book>(`/books/${selectedId}`, !!selectedId)
  const action = useAction()
  const { user, loading } = useSession()
  const login = useLogin()
  const [confirmed, setConfirmed] = useState(false)
  const query = useQueryClient()
  if (action.success) return <Submitted pointId={pointId} />
  const items = books.data?.pages.flatMap((page) => page.items) || []
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!selectedId || !pointId || !confirmed) return
    if (!user) {
      login()
      return
    }
    const body: ReportCreate = { type: 'book_brought', point_id: pointId, book_id: selectedId }
    void action
      .run(body, (key) => api.report(body, key))
      .then((result) => {
        if (result) void query.invalidateQueries()
      })
  }
  if (selectedId)
    return (
      <form className={s.form} onSubmit={submit}>
        {selected.isPending ? (
          <Loading />
        ) : selected.data ? (
          <div className={s.chooseBook}>
            <div>
              <Cover book={selected.data} />
            </div>
            <div>
              <h3>{selected.data.title}</h3>
              <p>{selected.data.author}</p>
            </div>
          </div>
        ) : (
          <ErrorNotice error={selected.error} />
        )}
        <Button
          variant="quiet"
          type="button"
          onClick={() => {
            setParams({})
            action.reset()
            setConfirmed(false)
          }}
        >
          Выбрать другую книгу
        </Button>
        <Checkbox checked={confirmed} onChange={() => setConfirmed(!confirmed)}>
          Книга уже на полке
        </Checkbox>
        <ActionFeedback action={action} />
        <Button
          disabled={loading || !selected.data || action.pending || !!action.wait}
          type="submit"
        >
          {action.pending
            ? 'Отправляем…'
            : action.wait
              ? `Повторить через ${action.wait} с`
              : user
                ? 'Отправить на проверку'
                : 'Войти и продолжить'}
        </Button>
      </form>
    )
  return (
    <>
      {books.isPending ? (
        <Loading />
      ) : books.error ? (
        <ErrorNotice
          error={books.error}
          onRetry={() => {
            void books.refetch()
          }}
        />
      ) : !items.length ? (
        <Empty
          title="Каталог пока пуст"
          action={
            <Link className={buttonClass()} to={`/points/${pointId}/bring/new`}>
              Добавить новую книгу
            </Link>
          }
        >
          Если вы уже оставили книгу на полке, добавьте её название, автора и фотографию.
        </Empty>
      ) : (
        <>
          <div className={s.choiceList}>
            {items.map((book) => (
              <Link className={s.chooseBook} key={book.id} to={`?book=${book.id}`}>
                <div>
                  <Cover book={book} />
                </div>
                <div>
                  <h3>{book.title}</h3>
                  <p>{book.author}</p>
                </div>
                <ChevronRight />
              </Link>
            ))}
          </div>
          <More query={books} />
        </>
      )}
    </>
  )
}
function NewReport({ pointId, mode }: { pointId: string; mode: 'new' | 'photo' }) {
  const [title, setTitle] = useState('')
  const [author, setAuthor] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const uploaded = useRef<{ file: File; image: ImageInfo; ownerId: string } | null>(null)
  const fileRevision = useRef(0)
  const [confirmed, setConfirmed] = useState(false)
  const { user, loading } = useSession()
  const login = useLogin()
  const action = useAction()
  const query = useQueryClient()
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!pointId || !file || (mode === 'new' && (!title.trim() || !author.trim() || !confirmed)))
      return
    if (!user) {
      login()
      return
    }
    void action
      .run(
        {
          pointId,
          title,
          author,
          file: [file.name, file.size, file.lastModified],
          revision: fileRevision.current,
          ownerId: user.id,
          mode,
        },
        async (key) => {
          if (uploaded.current?.file !== file || uploaded.current.ownerId !== user.id) {
            const image = await api.upload(file, mode === 'new' ? 'book_photo' : 'shelf_photo')
            uploaded.current = { file, image, ownerId: user.id }
          }
          const photo_id = uploaded.current.image.id
          const body: ReportCreate =
            mode === 'new'
              ? {
                  type: 'new_book',
                  title: title.trim(),
                  author: author.trim(),
                  photo_id,
                  point_id: pointId,
                }
              : { type: 'shelf_photo', point_id: pointId, photo_id }
          return api.report(body, key)
        },
      )
      .then((result) => {
        if (result) void query.invalidateQueries()
      })
  }
  if (action.success) return <Submitted pointId={pointId} />
  return (
    <form
      className={s.form}
      onSubmit={submit}
      style={mode === 'photo' ? { marginTop: 24 } : undefined}
    >
      {mode === 'new' && (
        <>
          <Field label="Название книги">
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              required
              maxLength={500}
              pattern=".*\S.*"
              placeholder="Как написано на обложке"
              autoComplete="off"
            />
          </Field>
          <Field label="Автор">
            <input
              value={author}
              onChange={(event) => setAuthor(event.target.value)}
              required
              maxLength={300}
              pattern=".*\S.*"
              placeholder="Имя и фамилия"
              autoComplete="off"
            />
          </Field>
        </>
      )}
      <PhotoField
        file={file}
        onChange={(next) => {
          fileRevision.current++
          setFile(next)
        }}
        required
      />
      {mode === 'new' ? (
        <Checkbox checked={confirmed} onChange={() => setConfirmed(!confirmed)}>
          Книга уже на полке
        </Checkbox>
      ) : (
        <Notice>
          Снимите полку целиком так, чтобы названия на корешках можно было прочитать. Избегайте лиц
          и личных данных в кадре.
        </Notice>
      )}
      <ActionFeedback action={action} />
      <Button type="submit" disabled={loading || action.pending || !!action.wait}>
        {action.pending
          ? 'Отправляем…'
          : action.wait
            ? `Повторить через ${action.wait} с`
            : user
              ? 'Отправить на проверку'
              : 'Войти и продолжить'}
      </Button>
      <p className={s.note}>Количество книг изменится после проверки администратором.</p>
    </form>
  )
}
