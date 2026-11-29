import { BookOpen, LibraryBig, UserRound, MapPin, ClipboardList, ShieldCheck } from 'lucide-react'
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom'
import { useEffect, useState } from 'react'
import { useSession } from './Auth'
import s from './Layout.module.css'

export function Layout() {
  const { user } = useSession()
  const location = useLocation()
  const [offline, setOffline] = useState(!navigator.onLine)
  useEffect(() => {
    const update = () => setOffline(!navigator.onLine)
    window.addEventListener('online', update)
    window.addEventListener('offline', update)
    return () => {
      window.removeEventListener('online', update)
      window.removeEventListener('offline', update)
    }
  }, [])
  useEffect(() => {
    window.scrollTo(0, 0)
    document.getElementById('main-content')?.focus()
  }, [location.pathname])
  return (
    <>
      <a className={s.skip} href="#main-content">
        К содержимому
      </a>
      {offline && (
        <div className={s.offline} role="status">
          Нет соединения. Заполненная форма сохранена на этой странице.
        </div>
      )}
      <header className={s.header}>
        <Link to="/" className={s.brand} aria-label="Листай — главная">
          <span className={s.mark}>
            <BookOpen />
          </span>
          листай
        </Link>
        <nav className={s.nav} aria-label="Основная навигация">
          <NavLink to="/" end>
            Точки
          </NavLink>
          <NavLink to="/books">Каталог книг</NavLink>
          {user?.role === 'admin' && <NavLink to="/admin">Управление</NavLink>}
        </nav>
        <Link to="/profile" className={s.profile} aria-label="Профиль">
          <UserRound />
        </Link>
      </header>
      <main id="main-content" tabIndex={-1} className={s.main}>
        <Outlet />
      </main>
      <footer className={s.footer}>
        <span>Хорошие книги находят новых читателей.</span>
        <span>Листай · Бесплатно и по любви к чтению</span>
      </footer>
      <nav className={s.mobileNav} aria-label="Мобильная навигация">
        <NavLink to="/" end>
          <MapPin />
          Точки
        </NavLink>
        <NavLink to="/books">
          <BookOpen />
          Книги
        </NavLink>
        <NavLink to="/profile">
          <UserRound />
          Профиль
        </NavLink>
      </nav>
    </>
  )
}
export function AdminLayout() {
  return (
    <>
      <div className={s.adminHead}>
        <div>
          <div className={s.adminTag}>Для команды Листай</div>
          <h1>Управление</h1>
        </div>
        <ShieldCheck />
      </div>
      <nav className={s.adminNav} aria-label="Управление">
        <NavLink to="/admin" end>
          <ClipboardList />
          Сообщения
        </NavLink>
        <NavLink to="/admin/points">
          <MapPin />
          Точки и остатки
        </NavLink>
        <NavLink to="/admin/books">
          <LibraryBig />
          Каталог
        </NavLink>
      </nav>
      <Outlet />
    </>
  )
}
