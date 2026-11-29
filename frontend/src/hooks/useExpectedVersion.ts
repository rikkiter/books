import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, request } from '../api/client'

// A background refetch must not silently approve overwriting a newer resource.
// Advance the form's baseline only after success or an explicit conflict refresh.
export function useExpectedVersion<T>(path: string, initial: number, select: (data: T) => number) {
  const [version, setVersion] = useState(initial)
  const query = useQueryClient()
  const reload = async () => {
    try {
      const fresh = await request<T>(path, { auth: path.startsWith('/admin') })
      query.setQueryData(['item', path], fresh)
      setVersion(select(fresh))
    } catch (error) {
      if (initial === 0 && error instanceof ApiError && error.status === 404) setVersion(0)
      else throw error
    }
  }
  return { version, setVersion, reload }
}
