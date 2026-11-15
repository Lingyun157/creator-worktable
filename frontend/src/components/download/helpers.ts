/**
 * 下载页公共推导逻辑：清晰度 / 素材类型选项一律以解析结果为准（API.md 2.2 / 2.3 / 4.1）
 */
import {
  MEDIA_TYPE_LABELS,
  QUALITY_LABELS,
  type ContentType,
  type MediaType,
  type QualityCode,
} from '@/types/common'
import type {
  CollectionSelection,
  DownloadBatchItem,
  DownloadBatchPayload,
  DownloadPayload,
  ParseResult,
} from '@/types/download'
import { uid } from '@/utils'
import type { DownloadFormState, ParseEntry } from './types'

/** 链接内容类型展示名（API.md 2.4） */
export const CONTENT_TYPE_LABELS: Record<ContentType, string> = {
  video: '单条视频',
  part: '分P',
  collection: '合集 / 播放列表',
  user_post: '用户作品',
}

/** 清晰度下拉项 */
export interface QualityChoice {
  code: QualityCode
  label: string
  /** 该档位预估体积，解析结果未给出时为 null */
  size: number | null
  disabled: boolean
  /** 禁用原因提示 */
  hint: string
}

/** 是否为合集 / 分P（需展示选集列表） */
export function isCollectionResult(result: ParseResult | null): boolean {
  if (!result) return false
  return (
    result.is_collection === true ||
    result.content_type === 'collection' ||
    result.content_type === 'part'
  )
}

/** 可选素材类型：取各子项 available_media_types 的并集；解析未给出时回退全量枚举 */
export function mediaTypeChoices(result: ParseResult | null): Array<{ code: MediaType; label: string }> {
  const set = new Set<MediaType>()
  for (const item of result?.items ?? []) {
    for (const type of item.available_media_types ?? []) set.add(type)
  }
  const list: MediaType[] = set.size > 0 ? Array.from(set) : ['video', 'audio', 'image']
  return list.map((code) => ({ code, label: MEDIA_TYPE_LABELS[code] ?? code }))
}

/**
 * 清晰度选项：以 items[].qualities[] 为准（已按画质从高到低排序）。
 * qualities 为空时回退 QUALITY_LABELS 全量枚举。
 * 音频模式下非 audio_only 档位禁用（API.md 2.3：audio_only 与 media_type=audio 搭配）。
 */
export function qualityChoices(result: ParseResult | null, mediaType: MediaType): QualityChoice[] {
  const seen = new Map<QualityCode, QualityChoice>()
  for (const item of result?.items ?? []) {
    for (const quality of item.qualities ?? []) {
      if (seen.has(quality.code)) continue
      seen.set(quality.code, {
        code: quality.code,
        label: quality.label || QUALITY_LABELS[quality.code] || quality.code,
        size: quality.size ?? null,
        disabled: false,
        hint: '',
      })
    }
  }

  if (seen.size === 0) {
    return (Object.keys(QUALITY_LABELS) as QualityCode[]).map((code) => ({
      code,
      label: QUALITY_LABELS[code],
      size: null,
      disabled: false,
      hint: '',
    }))
  }

  const list = Array.from(seen.values())
  if (mediaType !== 'audio') return list

  const audioOnly: QualityChoice = {
    code: 'audio_only',
    label: QUALITY_LABELS.audio_only,
    size: null,
    disabled: false,
    hint: '音频模式推荐',
  }
  const hasAudioOnly = seen.has('audio_only')
  return [
    ...(hasAudioOnly ? [] : [audioOnly]),
    ...list.map((choice) => ({
      ...choice,
      disabled: choice.code !== 'audio_only',
      hint: choice.code === 'audio_only' ? '' : '音频模式下不可用',
    })),
  ]
}

/** 默认清晰度：音频固定 audio_only，封面图固定 original，其余取首个可用档位 */
export function defaultQuality(
  result: ParseResult | null,
  mediaType: MediaType,
  fallback: QualityCode,
): QualityCode {
  if (mediaType === 'audio') return 'audio_only'
  if (mediaType === 'image') return 'original'
  const first = qualityChoices(result, mediaType).find((choice) => !choice.disabled)
  return first?.code ?? fallback
}

/** 归一化后端错误 / Error / 字符串，供逐条错误展示使用 */
export function describeError(error: unknown): { code: number | null; message: string } {
  if (error && typeof error === 'object') {
    const raw = error as { code?: unknown; message?: unknown }
    return {
      code: typeof raw.code === 'number' ? raw.code : null,
      message: typeof raw.message === 'string' && raw.message ? raw.message : '解析失败，请稍后重试',
    }
  }
  return { code: null, message: '解析失败，请稍后重试' }
}

/** 链接简写：host + 截断的 path，用于平台示例 chip */
export function shortUrl(url: string): string {
  try {
    const parsed = new URL(url)
    const path = parsed.pathname.length > 12 ? `${parsed.pathname.slice(0, 12)}…` : parsed.pathname
    return `${parsed.host}${path}`
  } catch {
    return url
  }
}

/** 解析凭证是否过期 */
export function isExpired(entry: ParseEntry, nowMs: number): boolean {
  return entry.expiresAt !== null && entry.expiresAt <= nowMs
}

/** 生成一条待解析条目 */
export function makeEntry(url: string, form: DownloadFormState): ParseEntry {
  return {
    id: uid('pe'),
    url,
    status: 'parsing',
    result: null,
    errorCode: null,
    errorMessage: '',
    expiresAt: null,
    selection: { mediaType: form.mediaType, quality: form.quality, indexes: [] },
  }
}

/** 新解析结果的首选清晰度：设置中的档位可用则沿用，否则取该结果首个可用档位 */
export function initialQuality(result: ParseResult | null, form: DownloadFormState): QualityCode {
  const choices = qualityChoices(result, form.mediaType)
  const matched = choices.find((choice) => choice.code === form.quality && !choice.disabled)
  return matched?.code ?? defaultQuality(result, form.mediaType, form.quality)
}

/** 合集选择：全选时 all=true 且不传 indexes（API.md 7.1） */
export function collectionOf(entry: ParseEntry): CollectionSelection | null {
  const result = entry.result
  if (!result || !isCollectionResult(result) || result.items.length === 0) return null
  const all = result.items.map((item) => item.index)
  const selected = entry.selection.indexes.filter((index) => all.includes(index)).sort((a, b) => a - b)
  if (selected.length >= all.length) return { all: true, indexes: [] }
  return { all: false, indexes: selected }
}

/**
 * 优先复用解析凭证：`POST /parse` 会返回 `parse_token`（有效期 = expires_in，默认 10 分钟），
 * 带上它服务端可省去重复解析（更快，也避免作品在两次请求间被删除导致的 20004）。
 * 凭证缺失时回退直接传 url，由服务端内部解析。
 */
function sourceOf(entry: ParseEntry): Pick<DownloadPayload, 'url' | 'parse_token'> {
  const token = entry.result?.parse_token
  if (token) return { parse_token: token }
  return { url: entry.url }
}

/** 单条下载载荷（POST /downloads），仅在单条链接时使用，可携带命名模板与合集选集 */
export function buildPayload(entry: ParseEntry, form: DownloadFormState): DownloadPayload {
  const payload: DownloadPayload = {
    ...sourceOf(entry),
    media_type: entry.selection.mediaType,
    quality: entry.selection.quality,
    tags: [...form.tags],
    auto_add_to_library: form.autoAddToLibrary,
  }
  if (form.categoryId !== null) payload.category_id = form.categoryId
  const template = form.namingTemplate.trim()
  if (template) payload.naming_template = template
  const collection = collectionOf(entry)
  if (collection) payload.collection = collection
  return payload
}

/**
 * 批量下载单条（POST /downloads/batch items）
 * 与单条下载保持一致：支持 parse_token 复用、命名模板、合集选集。
 */
export function buildBatchItem(entry: ParseEntry, form: DownloadFormState): DownloadBatchItem {
  const item: DownloadBatchItem = {
    ...sourceOf(entry),
    media_type: entry.selection.mediaType,
    quality: entry.selection.quality,
  }
  if (form.tags.length) item.tags = [...form.tags]
  if (form.categoryId !== null) item.category_id = form.categoryId
  const template = form.namingTemplate.trim()
  if (template) item.naming_template = template
  const collection = collectionOf(entry)
  if (collection) item.collection = collection
  return item
}

/** 批量下载公共默认值 */
export function batchDefaults(form: DownloadFormState): NonNullable<DownloadBatchPayload['defaults']> {
  const defaults: NonNullable<DownloadBatchPayload['defaults']> = {
    category_id: form.categoryId,
    media_type: form.mediaType,
    quality: form.quality,
    auto_add_to_library: form.autoAddToLibrary,
  }
  const template = form.namingTemplate.trim()
  if (template) defaults.naming_template = template
  return defaults
}
