/**
 * 链接解析 / 下载记录 类型（API.md 4.1 / 4.4 / 第六~七章）
 */
import type {
  CommonQuery,
  ContentType,
  MediaType,
  PageQuery,
  Platform,
  QualityCode,
  TaskStatus,
} from './common'

/** 清晰度选项 */
export interface QualityOption {
  code: QualityCode
  label: string
  format: string
  bitrate: number | null
  size: number | null
}

/** 解析出的子项（合集/分P 的一集） */
export interface ParseItem {
  item_id: string
  index: number
  title: string
  duration: number
  cover_url: string | null
  url: string
  qualities: QualityOption[]
  available_media_types: MediaType[]
  watermark_free: boolean
}

/** 作者信息 */
export interface ParseAuthor {
  id: string
  name: string
  avatar_url: string | null
}

/** 解析结果 */
export interface ParseResult {
  platform: Platform
  url: string
  content_id: string
  content_type: ContentType
  title: string
  author: ParseAuthor | null
  cover_url: string | null
  duration: number | null
  description: string | null
  is_collection: boolean
  items: ParseItem[]
  expires_in: number
  is_mock: boolean
  /**
   * 解析凭证（API.md 附录 B.1）：有效期同 expires_in（默认 10 分钟），
   * 提交下载时传入可省去服务端重复解析。
   */
  parse_token?: string
  /** 模拟模式下的原因说明（API.md 附录 B.1） */
  mock_reason?: string | null
  /**
   * 产出该结果的解析通道（API.md 4.1）：
   * `bilibili-api` 原生平台接口 / `yt-dlp` / `mock`
   */
  parse_source?: string
}

/** 单条解析请求 */
export interface ParsePayload {
  url: string
  expand_collection?: boolean
  force_refresh?: boolean
}

/** 批量解析请求 */
export interface ParseBatchPayload {
  urls: string[]
  expand_collection?: boolean
}

/** 批量解析单条结果 */
export interface ParseBatchItem {
  url: string
  success: boolean
  result: ParseResult | null
  error: { code: number; message: string } | null
}

export interface ParseBatchResult {
  total: number
  success_count: number
  failed_count: number
  items: ParseBatchItem[]
}

/** 平台能力清单 */
export interface PlatformInfo {
  code: Platform
  name: string
  icon: string
  enabled: boolean
  supported_content_types: ContentType[]
  url_examples: string[]
}

export interface MediaTypeOption {
  code: MediaType
  name: string
}

export interface PlatformsResult {
  platforms: PlatformInfo[]
  media_types: MediaTypeOption[]
}

/* ---------------- 下载 ---------------- */

/** 合集选择 */
export interface CollectionSelection {
  all: boolean
  indexes: number[]
}

/** 创建下载任务载荷 */
export interface DownloadPayload {
  url?: string
  parse_token?: string
  media_type?: MediaType
  quality?: QualityCode
  category_id?: number | null
  tags?: string[]
  save_dir?: string
  naming_template?: string
  collection?: CollectionSelection | null
  auto_add_to_library?: boolean
}

/** 批量下载单条（与单条下载同样支持命名模板与合集选集） */
export interface DownloadBatchItem {
  url?: string
  parse_token?: string
  media_type?: MediaType
  quality?: QualityCode
  category_id?: number | null
  tags?: string[]
  save_dir?: string
  naming_template?: string
  collection?: CollectionSelection | null
}

export interface DownloadBatchPayload {
  items: DownloadBatchItem[]
  defaults?: {
    media_type?: MediaType
    quality?: QualityCode
    category_id?: number | null
    auto_add_to_library?: boolean
    save_dir?: string
    naming_template?: string
  }
}

/** 创建下载任务返回 */
export interface DownloadCreateResult {
  task_ids: string[]
  tasks?: Array<{
    id: string
    type: string
    status: TaskStatus
    title: string
    ref_id: number | null
  }>
  total: number
  queue_position: number
}

/** 下载记录 */
export interface DownloadRecord {
  id: number
  task_id: string
  url: string
  platform: Platform
  content_id: string
  title: string
  author: string | null
  media_type: MediaType
  /** 实际落地值 */
  quality: QualityCode | null
  /** 请求值，与 quality 不同说明发生降级 */
  requested_quality: QualityCode | null
  status: TaskStatus
  progress: number
  file_path: string | null
  file_size: number | null
  duration: number | null
  retry_count: number
  error_code: number | null
  error_message: string | null
  material_id: number | null
  is_mock: boolean
  created_at: string
  finished_at: string | null
}

/** 下载记录查询参数 */
export interface DownloadListQuery extends PageQuery, CommonQuery {
  status?: TaskStatus[]
  platform?: Platform
  media_type?: MediaType
}

/** 下载状态统计 */
export interface DownloadSummary {
  total: number
  success: number
  failed: number
  running: number
  canceled: number
  success_rate: number
  total_size: number
  by_platform: Record<string, number>
}

export interface DownloadRetryResult {
  task_id: string
  status: TaskStatus
}

export interface DownloadDeleteResult {
  deleted: boolean
  file_deleted: boolean
}

export interface DownloadBatchDeletePayload {
  ids: number[]
  delete_file?: boolean
}

export interface DownloadBatchDeleteResult {
  deleted_count: number
  file_deleted_count: number
}
