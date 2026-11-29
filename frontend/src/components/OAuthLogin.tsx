import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'
import { loginWithoutSdk } from '../api/oauth'
import { webOrigin, yandexAuthError } from '../api/yandex'
import { Button, ErrorNotice } from './UI'

export function OAuthLogin() {
  const active = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [wait, setWait] = useState(0)
  useEffect(() => () => active.current?.abort(), [])
  useEffect(() => {
    if (!wait) return
    const timer = window.setTimeout(() => setWait((value) => Math.max(0, value - 1)), 1000)
    return () => clearTimeout(timer)
  }, [wait])
  if (location.origin !== webOrigin || !webOrigin.startsWith('https://')) return null
  return (
    <>
      <Button
        variant="secondary"
        disabled={busy || !!wait}
        onClick={() => {
          const controller = new AbortController()
          active.current = controller
          setBusy(true)
          setError(null)
          void loginWithoutSdk(controller.signal)
            .catch((cause: unknown) => {
              if (controller.signal.aborted) return
              setError(cause instanceof ApiError ? cause : yandexAuthError(cause, 'connect'))
              if (cause instanceof ApiError) setWait(cause.retryAfter)
            })
            .finally(() => {
              if (!controller.signal.aborted) setBusy(false)
            })
        }}
      >
        {wait ? `Повторить через ${wait} с` : 'Войти на странице Яндекса'}
      </Button>
      <p>Если кнопка Яндекс ID не работает, откройте вход в отдельном окне. Форма сохранится.</p>
      {busy && (
        <>
          <p role="status">Ожидаем завершения входа в окне Яндекса…</p>
          <Button
            variant="quiet"
            onClick={() => {
              active.current?.abort()
              setBusy(false)
            }}
          >
            Отменить ожидание
          </Button>
        </>
      )}
      <ErrorNotice error={error} />
    </>
  )
}
