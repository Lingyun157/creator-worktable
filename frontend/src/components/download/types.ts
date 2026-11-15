/**
 * 视频下载页内部状态类型（解析条目 + 每条链接的下载参数选择）
 */
import type { MediaType, QualityCode } from '@/types/common'
import type { ParseResult } from '@/types/download'

/** 单条链接的下载参数选择（卡片内可改，入库设置区可统一覆盖） */
export interface EntrySelection {
  mediaType: MediaType
  quality: QualityCode
  /** 合集要下载的子项序号（1 起，来自 ParseItem.index） */
  indexes: number[]
}

/** 一次解析任务对应的一条链接 */
export interface ParseEntry {
  id: string
  url: string
  status: 'parsing' | 'success' | 'failed'
  result: ParseResult | null
  errorCode: number | null
  errorMessage: string
  /** 解析凭证过期时间戳（ms）；null 表示未返回有效期，不做倒计时 */
  expiresAt: number | null
  selection: EntrySelection
}

/** 入库设置表单：全局一次设置，应用到所有待下载项 */
export interface DownloadFormState {
  mediaType: MediaType
  quality: QualityCode
  categoryId: number | null
  tags: string[]
  namingTemplate: string
  autoAddToLibrary: boolean
}
