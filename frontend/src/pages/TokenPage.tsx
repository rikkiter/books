import { useEffect, useState } from 'react'
import { loadScript, webOrigin } from '../api/yandex'
import { ErrorNotice, Notice } from '../components/UI'

export function TokenPage() {
  const [error, setError] = useState<Error | null>(() =>
    location.origin !== webOrigin || !webOrigin.startsWith('https://')
      ? new Error('Адрес страницы не соответствует настройкам входа.')
      : null,
  )
  useEffect(() => {
    if (location.origin !== webOrigin || !webOrigin.startsWith('https://')) {
      return
    }
    void loadScript(
      'https://yastatic.net/s3/passport-sdk/autofill/v1/sdk-suggest-token-with-polyfills-latest.js',
    )
      .then(async () => {
        if (!window.YaSendSuggestToken) throw new Error('Не удалось завершить вход.')
        await window.YaSendSuggestToken(webOrigin, {})
        // The official SDK reads the fragment. Never inspect or render it ourselves.
        history.replaceState(null, '', '/auth/yandex/token')
      })
      .catch(() => {
        setError(new Error('Не удалось завершить вход. Вернитесь в исходное окно.'))
      })
  }, [])
  return (
    <main style={{ maxWidth: 520, margin: '12vh auto', padding: 24 }}>
      <h1>Завершаем вход</h1>
      <br />
      {error ? (
        <ErrorNotice error={error} />
      ) : (
        <Notice>Вернитесь в окно Листай после завершения входа.</Notice>
      )}
    </main>
  )
}
