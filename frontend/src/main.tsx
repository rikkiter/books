import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { ApiError } from './api/client'
import { AuthProvider } from './components/Auth'
import { AdminLayout, Layout } from './components/Layout'
import { BookPage, CatalogPage, PointPage, PointsPage, ProfilePage } from './pages/Reader'
import { BringPage } from './pages/Bring'
import { TokenPage } from './pages/TokenPage'
import { OAuthCompletePage } from './pages/OAuthCompletePage'
import {
  AdminGuard,
  AdminBooks,
  AdminPoints,
  BookEditor,
  PointEditor,
  InventoryPage,
  ReportsPage,
  ReportPage,
} from './pages/Admin'
import { Empty } from './components/UI'
import './styles/global.css'

const client = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30000,
      retry: (count, error) =>
        !(error instanceof ApiError && [401, 403, 404, 409, 422, 429].includes(error.status)) &&
        count < 1,
      refetchOnWindowFocus: true,
    },
    mutations: { retry: false },
  },
})

createRoot(document.getElementById('root')!).render(
  location.pathname === '/auth/yandex/token' ? (
    <TokenPage />
  ) : location.pathname === '/auth/yandex/complete' ? (
    <OAuthCompletePage />
  ) : (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AuthProvider>
          <Routes>
            <Route element={<Layout />}>
              <Route index element={<PointsPage />} />
              <Route path="books" element={<CatalogPage />} />
              <Route path="books/:bookId" element={<BookPage />} />
              <Route path="points/:pointId" element={<PointPage />} />
              <Route path="points/:pointId/books/:bookId" element={<BookPage />} />
              <Route path="points/:pointId/bring" element={<BringPage />} />
              <Route path="points/:pointId/bring/new" element={<BringPage mode="new" />} />
              <Route path="points/:pointId/photo" element={<BringPage mode="photo" />} />
              <Route path="profile" element={<ProfilePage />} />
              <Route element={<AdminGuard />}>
                <Route path="admin" element={<AdminLayout />}>
                  <Route index element={<ReportsPage />} />
                  <Route path="reports/:reportId" element={<ReportPage />} />
                  <Route path="points" element={<AdminPoints />} />
                  <Route path="points/new" element={<PointEditor />} />
                  <Route path="points/:pointId/edit" element={<PointEditor />} />
                  <Route path="points/:pointId/inventory" element={<InventoryPage />} />
                  <Route path="books" element={<AdminBooks />} />
                  <Route path="books/new" element={<BookEditor />} />
                  <Route path="books/:bookId/edit" element={<BookEditor />} />
                </Route>
              </Route>
              <Route
                path="404"
                element={
                  <Empty title="Эта страница не нашлась">
                    Выберите точку или откройте каталог книг через меню.
                  </Empty>
                }
              />
              <Route path="*" element={<Navigate to="/404" replace />} />
            </Route>
          </Routes>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  ),
)
