import { act, renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { expect, it, vi } from 'vitest'
import { useExpectedVersion } from './useExpectedVersion'

it('keeps a dirty form baseline during background updates and advances only on explicit reload', async () => {
  const client = new QueryClient()
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  const { result, rerender } = renderHook(
    ({ version }) =>
      useExpectedVersion<{ version: number }>('/books/test', version, (data) => data.version),
    { initialProps: { version: 3 }, wrapper },
  )
  rerender({ version: 4 })
  expect(result.current.version).toBe(3)
  vi.stubGlobal(
    'fetch',
    vi.fn(
      async () =>
        new Response(JSON.stringify({ version: 8 }), {
          headers: { 'Content-Type': 'application/json' },
        }),
    ),
  )
  await act(async () => {
    await result.current.reload()
  })
  expect(result.current.version).toBe(8)
})
