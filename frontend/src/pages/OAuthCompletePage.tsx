import { useEffect, useState } from 'react'
import { oauthChannel, oauthError } from '../api/oauth'
import { webOrigin } from '../api/yandex'
import { Button, ErrorNotice } from '../components/UI'

export function OAuthCompletePage() {
  const [response] = useState(() => {
    const params = new URLSearchParams(location.search)
    return {
      result: params.get('result'),
      attempt: params.get('attempt'),
      code: params.get('code'),
    }
  })
  useEffect(() => {
    history.replaceState(null, '', '/auth/yandex/complete')
    if (location.origin !== webOrigin || !['success', 'error'].includes(response.result || ''))
      return
    const message = { type: oauthChannel, ...response }
    window.opener?.postMessage(message, webOrigin)
    if (typeof BroadcastChannel !== 'undefined') {
      const channel = new BroadcastChannel(oauthChannel)
      channel.postMessage(message)
      channel.close()
    }
  }, [response])
  return (
    <main style={{ maxWidth: 480, margin: '4rem auto', padding: '1rem' }}>
      <h1>Вход через Яндекс</h1>
      {response.result === 'success' ? (
        <p>Вернитесь в исходное окно «Листай». Оно проверит сессию и сохранит вашу форму.</p>
      ) : response.result === 'error' ? (
        <ErrorNotice error={oauthError(response.code)} />
      ) : (
        <p role="status">Открываем страницу Яндекса…</p>
      )}
      <Button onClick={() => window.close()}>Закрыть окно</Button>
    </main>
  )
}
