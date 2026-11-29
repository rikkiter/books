import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../api/client'

export function useAction() {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [wait, setWait] = useState(0)
  const [success, setSuccess] = useState(false)
  const inFlight = useRef(false)
  const keys = useRef(new Map<string, string>())
  useEffect(() => {
    if (!wait) return
    const timer = window.setTimeout(() => setWait((value) => Math.max(0, value - 1)), 1000)
    return () => clearTimeout(timer)
  }, [wait])
  const run = useCallback(
    async <T>(body: unknown, action: (key: string) => Promise<T>): Promise<T | undefined> => {
      if (inFlight.current || wait) return
      inFlight.current = true
      setPending(true)
      setError(null)
      setSuccess(false)
      const fingerprint = JSON.stringify(body)
      let key = keys.current.get(fingerprint)
      if (!key) {
        key = crypto.randomUUID()
        keys.current.set(fingerprint, key)
      }
      try {
        const value = await action(key)
        keys.current.delete(fingerprint)
        setSuccess(true)
        return value
      } catch (cause) {
        const failure =
          cause instanceof Error ? cause : new Error('Не получилось отправить. Попробуйте ещё раз.')
        setError(failure)
        if (failure instanceof ApiError) setWait(failure.retryAfter)
        return undefined
      } finally {
        inFlight.current = false
        setPending(false)
      }
    },
    [wait],
  )
  return {
    pending,
    error,
    wait,
    success,
    run,
    reset: () => {
      setError(null)
      setSuccess(false)
    },
  }
}
