import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Heart,
  LibraryBig,
  MapPin,
  Plus,
  Camera,
  AlertTriangle,
  CheckCircle2,
  UserRound,
  LogOut,
  ShieldCheck,
} from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useItem, useList } from '../hooks/useData'
import { useAction } from '../hooks/useAction'
import { loadSession, logout } from '../api/client'
import { api } from '../api/catalog'
import type { Book, BookAtPoint, Placement, Point, ReportCreate } from '../api/types'
import { useLogin, useSession } from '../components/Auth'
import {
  ActionFeedback,
  Badge,
  Button,
  buttonClass,
  Cover,
  Empty,
  ErrorNotice,
  Loading,
  Modal,
  More,
  Notice,
} from '../components/UI'
import s from './Pages.module.css'

export const date = (value: string) =>
  new Intl.DateTimeFormat('ru-RU', { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(value),
  )
export function Back({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className={s.back}>
      <ChevronLeft />
      {children}
    </Link>
  )
}
export function PointContext({ point }: { point: Point }) {
  return (
    <div className={s.context}>
      <MapPin />
      <div>
        <span>Книга на точке</span>
        <strong>{point.name}</strong>
      </div>
    </div>
  )
}
function BookCard({ book, stock, pointId }: { book: Book; stock?: BookAtPoint; pointId?: string }) {
  return (
    <Link
      className={s.bookCard}
      to={pointId ? `/points/${pointId}/books/${book.id}` : `/books/${book.id}`}
    >
      <Cover book={book} />
      <h3>{book.title}</h3>
      <p>{book.author}</p>
      {stock && (
        <>
          <span className={s.stock}>
            <Check />
            {stock.stock.quantity} экз. на полке
          </span>
          {stock.possible_absence.pending_reports_count > 0 && (
            <span className={s.warning}>
              <AlertTriangle />
              Наличие под вопросом
            </span>
          )}
        </>
      )}
    </Link>
  )
}
export function PointsPage() {
  const query = useList<Point>('/points')
  const items = query.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <div className={s.intro}>
        <div>
          <div className={s.eyebrow}>Букшеринг в твоём городе</div>
          <h1>Книги рядом</h1>
          <p className={s.subtitle}>
            Бери бесплатно. Делись прочитанным.
            <br />
            Новая история может ждать на соседней полке.
          </p>
        </div>
        <div className={s.heroArt} aria-hidden="true">
          <i className={s.artBook} />
          <i className={s.artBook} />
          <i className={s.artBook} />
        </div>
      </div>
      <div className={s.sectionHead}>
        <h2>Партнёрские точки</h2>
        <small>Выбери свою полку</small>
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
        <Empty title="Скоро здесь появятся полки">
          Мы готовим первые партнёрские точки. Загляните чуть позже — у хороших историй всё впереди.
        </Empty>
      ) : (
        <>
          <div className={s.points}>
            {items.map((point) => (
              <Link key={point.id} to={`/points/${point.id}`} className={s.pointCard}>
                <div className={s.pointTop}>
                  <span className={s.pointIcon}>
                    <LibraryBig />
                  </span>
                  <Badge closed={point.status !== 'active'}>
                    {point.status === 'active' ? 'Можно заглянуть' : 'Временно закрыта'}
                  </Badge>
                </div>
                <div>
                  <h2>{point.name}</h2>
                  <span className={s.meta}>
                    <MapPin />
                    {point.address}
                  </span>
                </div>
                <span className={s.meta}>
                  <Clock3 />
                  {point.opening_hours}
                </span>
                <div className={s.pointBottom}>
                  Посмотреть полку
                  <ChevronRight />
                </div>
              </Link>
            ))}
          </div>
          <More query={query} />
        </>
      )}
      <div className={s.help}>
        <Heart />
        <div>
          <h3>Книги любят путешествовать</h3>
          <p>Бери книгу с полки или оставь свою. Возвращать необязательно, делиться — приятно.</p>
        </div>
      </div>
    </>
  )
}
export function CatalogPage() {
  const query = useList<Book>('/books')
  const items = query.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <div className={s.intro}>
        <div>
          <div className={s.eyebrow}>У каждой книги — продолжение</div>
          <h1>Каталог книг</h1>
          <p className={s.subtitle}>
            Знакомые авторы и новые открытия. Открой книгу, чтобы узнать, на каких точках она есть.
          </p>
        </div>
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
        <Empty title="Первые истории ещё впереди">
          Книги появятся здесь после проверки. Принести свою можно на выбранную точку.
        </Empty>
      ) : (
        <>
          <div className={s.books}>
            {items.map((book) => (
              <BookCard key={book.id} book={book} />
            ))}
          </div>
          <More query={query} />
        </>
      )}
    </>
  )
}
export function PointPage() {
  const { pointId = '' } = useParams()
  const query = useItem<Point>(`/points/${pointId}`)
  const books = useList<BookAtPoint>(`/points/${pointId}/books`)
  const [photoFailed, setPhotoFailed] = useState(false)
  const point = query.data
  if (query.isPending) return <Loading />
  if (!point)
    return (
      <ErrorNotice
        error={query.error}
        onRetry={() => {
          void query.refetch()
        }}
      />
    )
  const items = books.data?.pages.flatMap((page) => page.items) || []
  return (
    <>
      <Back to="/">Все точки</Back>
      <div className={s.pointDetail}>
        <div>
          <Badge closed={point.status !== 'active'}>
            {point.status === 'active' ? 'Партнёрская точка' : 'Временно закрыта'}
          </Badge>
          <br />
          <br />
          <h1>{point.name}</h1>
          <div className={s.pointInfo}>
            <div className={s.meta}>
              <MapPin />
              {point.address}
            </div>
            <div className={s.meta}>
              <LibraryBig />
              {point.location_description}
            </div>
            <div className={s.meta}>
              <Clock3 />
              {point.opening_hours}
            </div>
          </div>
        </div>
        {point.photo && !photoFailed ? (
          <img
            className={s.pointPhoto}
            src={point.photo.url}
            alt={`Расположение полки: ${point.name}`}
            onError={() => setPhotoFailed(true)}
          />
        ) : (
          <div className={s.landmark}>
            <LibraryBig />
            <h3>Как найти полку</h3>
            <p>{point.landmark || point.location_description}</p>
          </div>
        )}
      </div>
      {point.status !== 'active' && (
        <Notice warning>
          Доступ к полке временно закрыт. Перед визитом выберите другую точку.
        </Notice>
      )}
      <div className={s.actions}>
        <Link className={buttonClass()} to={`/points/${pointId}/bring`}>
          <Plus />
          Принёс книгу
        </Link>
        <Link className={buttonClass('secondary')} to={`/points/${pointId}/photo`}>
          <Camera />
          Фото полки
        </Link>
      </div>
      <div className={s.sectionHead}>
        <h2>На полке</h2>
        <small>Подтверждено командой</small>
      </div>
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
        <Empty title="На полке пока нет книг">
          Вы можете оставить свою книгу и рассказать нам об этом. Она появится в каталоге после
          проверки.
        </Empty>
      ) : (
        <>
          <div className={s.books}>
            {items.map((item) => (
              <BookCard key={item.book.id} book={item.book} stock={item} pointId={pointId} />
            ))}
          </div>
          <More query={books} />
        </>
      )}
    </>
  )
}
function Availability({ placement }: { placement: Pick<Placement, 'stock' | 'possible_absence'> }) {
  return (
    <>
      <div className={s.stock}>
        <CheckCircle2 />
        {placement.stock.quantity} экз. на полке
      </div>
      <p className={s.note}>Проверено {date(placement.stock.last_verified_at)}</p>
      {placement.possible_absence.pending_reports_count > 0 && (
        <Notice warning>
          Книгу могли забрать. Есть сообщение о возможном отсутствии, которое мы ещё проверяем.
        </Notice>
      )}
    </>
  )
}
export function ReportButtons({ pointId, bookId }: { pointId: string; bookId: string }) {
  const [type, setType] = useState<'book_taken' | 'book_missing' | null>(null)
  const action = useAction()
  const login = useLogin()
  const { user } = useSession()
  const query = useQueryClient()
  return (
    <>
      <div className={s.actions}>
        <Button
          onClick={() => {
            action.reset()
            setType('book_taken')
          }}
        >
          <BookOpen />
          Забрал книгу
        </Button>
        <Button
          variant="secondary"
          onClick={() => {
            action.reset()
            setType('book_missing')
          }}
        >
          Книги нет
        </Button>
      </div>
      {type && (
        <Modal
          title={
            action.success
              ? 'Спасибо, что рассказали'
              : type === 'book_taken'
                ? 'Уже забрали книгу?'
                : 'Книги нет на полке?'
          }
          onClose={() => setType(null)}
        >
          {action.success ? (
            <>
              <Notice>
                Отметка отправлена на проверку. Подтверждённое количество обновит администратор.
              </Notice>
              <Button onClick={() => setType(null)}>Понятно</Button>
            </>
          ) : (
            <>
              <p>
                {type === 'book_taken'
                  ? 'Отметка добровольная. Возвращать книгу или платить за неё не нужно.'
                  : 'Сообщите нам, если вы уже проверили полку и не нашли книгу.'}
              </p>
              <ActionFeedback action={action} />
              <Button
                disabled={action.pending || !!action.wait}
                onClick={() => {
                  if (!user) {
                    login()
                    return
                  }
                  const body: ReportCreate = { type, point_id: pointId, book_id: bookId }
                  void action
                    .run(body, (key) => api.report(body, key))
                    .then((result) => {
                      if (result) void query.invalidateQueries()
                    })
                }}
              >
                {action.pending
                  ? 'Отправляем…'
                  : action.wait
                    ? `Повторить через ${action.wait} с`
                    : user
                      ? 'Подтвердить отметку'
                      : 'Войти и продолжить'}
              </Button>
            </>
          )}
        </Modal>
      )}
    </>
  )
}
export function BookPage() {
  const { bookId = '', pointId } = useParams()
  const query = useItem<Book>(`/books/${bookId}`)
  const atPoint = useItem<BookAtPoint>(`/points/${pointId}/books/${bookId}`, !!pointId)
  const point = useItem<Point>(`/points/${pointId}`, !!pointId)
  const placements = useList<Placement>(`/books/${bookId}/points`, {}, !pointId)
  const book = query.data
  if (query.isPending) return <Loading />
  if (!book)
    return (
      <ErrorNotice
        error={query.error}
        onRetry={() => {
          void query.refetch()
        }}
      />
    )
  return (
    <>
      <Back to={pointId ? `/points/${pointId}` : '/books'}>
        {pointId ? 'К полке' : 'Каталог книг'}
      </Back>
      <div className={s.detail}>
        <div>
          <Cover book={book} />
        </div>
        <div>
          <div className={s.eyebrow}>История для тебя</div>
          <h1>{book.title}</h1>
          <p className={s.author}>{book.author}</p>
          {pointId ? (
            <>
              {point.data && (
                <Link to={`/points/${pointId}`}>
                  <PointContext point={point.data} />
                </Link>
              )}
              {point.error && <ErrorNotice error={point.error} />}
              {atPoint.isPending ? (
                <Loading />
              ) : atPoint.error ? (
                <ErrorNotice
                  error={atPoint.error}
                  onRetry={() => {
                    void atPoint.refetch()
                  }}
                />
              ) : (
                atPoint.data && (
                  <>
                    <div className={s.placements}>
                      <Availability placement={atPoint.data} />
                    </div>
                    <ReportButtons pointId={pointId} bookId={bookId} />
                  </>
                )
              )}
            </>
          ) : (
            <div className={s.placements}>
              <h2>Где почитать</h2>
              {placements.isPending ? (
                <Loading />
              ) : placements.error ? (
                <ErrorNotice
                  error={placements.error}
                  onRetry={() => {
                    void placements.refetch()
                  }}
                />
              ) : !placements.data?.pages[0]?.items.length ? (
                <Empty title="Пока нет на полках">
                  Книга есть в каталоге, но её наличие на точках ещё не подтверждено.
                </Empty>
              ) : (
                <>
                  {placements.data.pages
                    .flatMap((page) => page.items)
                    .map((item) => (
                      <div key={item.point.id} className={s.placement}>
                        <Link to={`/points/${item.point.id}`}>
                          <h3>{item.point.name}</h3>
                        </Link>
                        {item.point.status !== 'active' && <Badge closed>Временно закрыта</Badge>}
                        <Availability placement={item} />
                        <Link
                          className={buttonClass('quiet')}
                          to={`/points/${item.point.id}/books/${bookId}`}
                        >
                          Открыть на точке
                        </Link>
                      </div>
                    ))}
                  <More query={placements} />
                </>
              )}
            </div>
          )}
          <p className={s.note}>
            Бери бесплатно. Отметки добровольные, возвращать книгу необязательно.
          </p>
        </div>
      </div>
    </>
  )
}
export function ProfilePage() {
  const { user, loading, error } = useSession()
  const login = useLogin()
  const action = useAction()
  const [confirm, setConfirm] = useState(false)
  if (loading) return <Loading />
  return (
    <div className={s.profile}>
      <div className={s.avatar}>
        <UserRound />
      </div>
      <h1>{user?.display_name || 'Место для читателя'}</h1>
      <p>
        {user
          ? 'Спасибо, что помогаете книгам находить новых читателей.'
          : 'Войдите, чтобы отмечать книги и отправлять фотографии полок.'}
      </p>
      <ErrorNotice
        error={error}
        onRetry={() => {
          void loadSession()
        }}
      />
      {user ? (
        <>
          <Notice>Книги бесплатные, отметки добровольные. Никаких сроков возврата.</Notice>
          {user.role === 'admin' && (
            <Link to="/admin" className={buttonClass()}>
              <ShieldCheck />
              Перейти к управлению
            </Link>
          )}
          <Button variant="secondary" onClick={() => setConfirm(true)}>
            <LogOut />
            Выйти из профиля
          </Button>
        </>
      ) : (
        <Button onClick={login}>Войти через Яндекс ID</Button>
      )}
      {confirm && (
        <Modal title="Выйти из профиля?" onClose={() => setConfirm(false)}>
          <p>Посмотреть точки и книги можно и без входа.</p>
          <ActionFeedback action={action} />
          <Button
            variant="secondary"
            disabled={action.pending}
            onClick={() => {
              void action.run('logout', async () => {
                await logout()
                setConfirm(false)
              })
            }}
          >
            Выйти
          </Button>
        </Modal>
      )}
    </div>
  )
}
