import { request } from './client'
import type { ImageInfo, Report, ReportCreate, Schema } from './types'

export const api = {
  report: (body: ReportCreate, key: string) =>
    request<Report>('/reports', { method: 'POST', body, key, auth: true }),
  upload: (file: File, purpose: Schema['ImagePurpose']) => {
    const body = new FormData()
    body.set('file', file)
    body.set('purpose', purpose)
    return request<ImageInfo>('/images', { method: 'POST', body, auth: true })
  },
}
