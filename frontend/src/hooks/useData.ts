import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { queryString, request } from '../api/client'
import type { Page } from '../api/types'

export function useList<T>(
  path: string,
  filters: Record<string, string | boolean | undefined> = {},
  enabled = true,
) {
  return useInfiniteQuery({
    queryKey: ['list', path, filters],
    enabled,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) =>
      request<Page<T>>(`${path}${queryString({ ...filters, limit: 30, cursor: pageParam })}`, {
        auth: path.startsWith('/admin'),
      }),
    getNextPageParam: (page) => page.next_cursor,
  })
}
export function useItem<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: ['item', path],
    queryFn: () => request<T>(path, { auth: path.startsWith('/admin') }),
    enabled,
  })
}
