import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, getCsrf, loadSession, loginWithYandex, sessionStore } from '../api/client'
import {
  clientId,
  initYandex,
  resetYandex,
  webOrigin,
  yandexAuthError,
  yandexCancelled,
} from '../api/yandex'
import { Button, ErrorNotice, Modal, Notice } from './UI'
import { OAuthLogin } from './OAuthLogin'

const LoginContext = createContext<() => void>(() => {})
export function useSession() {
  return useSyncExternalStore(sessionStore.subscribe, sessionStore.snapshot)
}
export function useLogin() {
  return useContext(LoginContext)
}

function YandexLogin() {
  const [error, setError] = useState<Error | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [busy, setBusy] = useState(true)
  const [wait, setWait] = useState(0)
  const [fallback, setFallback] = useState(false)
  useEffect(() => {
    if (!wait) return
    const timer = window.setTimeout(() => setWait((value) => Math.max(0, value - 1)), 1000)
    return () => clearTimeout(timer)
  }, [wait])
  const unavailable =
    !clientId || location.origin !== webOrigin || !webOrigin.startsWith('https://')
  useEffect(() => {
    if (unavailable) return
    let active = true
    let phase: 'connect' | 'authorize' = 'connect'
    const controller = new AbortController()
    const container = document.getElementById('yandex-signin')
    container?.replaceChildren()
    void getCsrf()
      .then(() => {
        if (active) return initYandex('yandex-signin', controller.signal)
      })
      .then(async (result) => {
        if (!active || !result) return
        phase = 'authorize'
        setBusy(false)
        const data = await result.handler()
        if (!active) return
        if (!data.access_token) throw new Error('Вход не завершён. Попробуйте ещё раз.')
        setBusy(true)
        await loginWithYandex(data.access_token)
      })
      .catch((cause: unknown) => {
        if (active) {
          resetYandex()
          setError(cause instanceof ApiError ? cause : yandexAuthError(cause, phase))
          setFallback(
            !(cause instanceof ApiError) && (phase === 'connect' || !yandexCancelled(cause)),
          )
          if (cause instanceof ApiError) setWait(cause.retryAfter)
          container?.replaceChildren()
          setBusy(false)
        }
      })
    return () => {
      active = false
      controller.abort()
      resetYandex()
      container?.replaceChildren()
    }
  }, [attempt, unavailable])
  if (unavailable)
    return (
      <>
        <Notice>
          Кнопка Яндекс ID для этого адреса не настроена. Точки и книги можно смотреть без входа.
          Заполненная форма останется на месте.
        </Notice>
        <OAuthLogin />
      </>
    )
  return (
    <>
      <div id="yandex-signin" />
      {busy && <p role="status">Подключаем Яндекс ID…</p>}
      <ErrorNotice error={error} />
      {error && (
        <Button
          disabled={busy || !!wait}
          onClick={() => {
            setBusy(true)
            setError(null)
            setFallback(false)
            setAttempt((value) => value + 1)
          }}
        >
          {wait ? `Повторить через ${wait} с` : 'Попробовать снова'}
        </Button>
      )}
      {fallback && <OAuthLogin />}
    </>
  )
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const close = useCallback(() => setOpen(false), [])
  const login = useCallback(() => setOpen(true), [])
  const { user } = useSession()
  const query = useQueryClient()
  const previous = useRef(user?.id)
  useEffect(() => {
    void loadSession()
  }, [])
  useEffect(() => {
    if (previous.current && previous.current !== user?.id) query.clear()
    previous.current = user?.id
  }, [user, query])
  useEffect(
    () =>
      sessionStore.subscribe(() => {
        if (sessionStore.snapshot().user) setOpen(false)
      }),
    [],
  )
  return (
    <LoginContext value={login}>
      {children}
      {open && !user && (
        <Modal title="Рады видеть вас" onClose={close}>
          <p>Войдите, чтобы делиться книгами и помогать нам проверять полки.</p>
          <YandexLogin />
          <Button variant="quiet" onClick={close}>
            Продолжить просмотр
          </Button>
        </Modal>
      )}
    </LoginContext>
  )
}
