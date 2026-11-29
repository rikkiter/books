import type { components } from './generated'

export type Schema = components['schemas']
export type User = Schema['User']
export type Point = Schema['Point']
export type Book = Schema['Book']
export type BookAtPoint = Schema['BookAtPoint']
export type Placement = Schema['BookPlacement']
export type Report = Schema['Report']
export type ReportCreate = Schema['ReportCreateRequest']
export type ReportProcess = Schema['ReportProcessRequest']
export type ImageInfo = Schema['Image']
export type Page<T> = { items: T[]; next_cursor: string | null }
