/**
 * 通用类型与枚举字典（对应 API.md 第一~三章）
 */

/** 统一响应体 */
export interface ApiResponse<T = unknown> {
  code: number
  message: string
  data: T
  request_id: string
}

/** 分页请求参数 */
export interface PageQuery {
  page?: number
  page_size?: number
}

/** 分页响应体 */
export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

/** 排序方向 */
export type SortOrder = 'asc' | 'desc'

/** 通用查询参数 */
export interface CommonQuery {
  keyword?: string
  sort_by?: string
  order?: SortOrder
  start_date?: string
  end_date?: string
}

/* ---------------- 枚举字典 ---------------- */

/** 平台 */
export type Platform = 'bilibili' | 'douyin' | 'local'

/** 素材类型 */
export type MediaType = 'video' | 'audio' | 'image'

/** 清晰度 */
export type QualityCode =
  | 'original'
  | '4k'
  | '1080p'
  | '720p'
  | '480p'
  | '360p'
  | 'audio_only'

/** 链接内容类型 */
export type ContentType = 'video' | 'part' | 'collection' | 'user_post'

/** 任务类型 */
export type TaskType =
  | 'download'
  | 'import'
  | 'convert'
  | 'trim'
  | 'extract_audio'
  | 'compress'
  | 'subtitle'
  | 'crop_cover'
  | 'backup'
  | 'dedup_scan'

/** 任务状态 */
export type TaskStatus =
  | 'pending'
  | 'queued'
  | 'running'
  | 'paused'
  | 'success'
  | 'failed'
  | 'canceled'

/** 素材状态 */
export type MaterialStatus = 'ready' | 'missing' | 'corrupted'

/** 查重保留策略 */
export type DupStrategy = 'keep_largest' | 'keep_earliest' | 'keep_highest_quality'

/** 导入模式 */
export type ImportMode = 'copy' | 'move' | 'reference'

/** 备份范围 / 格式 */
export type BackupScope = 'all' | 'categories' | 'materials'
export type BackupFormat = 'zip' | 'copy'

/** 剪辑软件目标 */
export type EditorTarget = 'premiere' | 'jianying'

/** 批量操作动作 */
export type BatchAction = 'add_tags' | 'remove_tags' | 'move_category' | 'delete'

/** 字幕格式 / 裁剪模式 / 压缩模式 / 截取模式 */
export type SubtitleFormat = 'srt' | 'vtt' | 'txt'
export type CropMode = 'cover' | 'contain' | 'stretch'
export type CompressMode = 'crf' | 'target_size'
export type TrimMode = 'fast' | 'precise'

/** 界面主题 */
export type ThemeMode = 'light' | 'dark' | 'auto'

/** 界面皮肤预设：aemeath = 爱弥斯主题，native = 原生简洁，custom = 用户 DIY */
export type SkinId = 'aemeath' | 'native' | 'custom'

/* ---------------- 枚举展示映射 ---------------- */

export const PLATFORM_LABELS: Record<Platform, string> = {
  bilibili: 'B站',
  douyin: '抖音',
  local: '本地',
}

export const MEDIA_TYPE_LABELS: Record<MediaType, string> = {
  video: '视频',
  audio: '音频',
  image: '图片',
}

export const QUALITY_LABELS: Record<QualityCode, string> = {
  original: '原画质',
  '4k': '4K 超清',
  '1080p': '1080P',
  '720p': '720P',
  '480p': '480P',
  '360p': '360P',
  audio_only: '仅音频',
}

export const TASK_STATUS_LABELS: Record<TaskStatus, string> = {
  pending: '等待中',
  queued: '排队中',
  running: '进行中',
  paused: '已暂停',
  success: '已完成',
  failed: '失败',
  canceled: '已取消',
}

export const TASK_TYPE_LABELS: Record<TaskType, string> = {
  download: '素材下载',
  import: '本地导入',
  convert: '格式转换',
  trim: '片段截取',
  extract_audio: '音频分离',
  compress: '画质压缩',
  subtitle: '字幕提取',
  crop_cover: '封面裁剪',
  backup: '素材备份',
  dedup_scan: '重复检测',
}

/** Element Plus tag type 映射 */
export const TASK_STATUS_TAG: Record<TaskStatus, 'success' | 'info' | 'warning' | 'danger' | 'primary'> = {
  pending: 'info',
  queued: 'info',
  running: 'primary',
  paused: 'warning',
  success: 'success',
  failed: 'danger',
  canceled: 'info',
}

export const MATERIAL_STATUS_LABELS: Record<MaterialStatus, string> = {
  ready: '正常',
  missing: '文件丢失',
  corrupted: '文件损坏',
}

/** 语义化错误码（API.md 第三章） */
export enum ApiCode {
  OK = 0,
  VALIDATION_ERROR = 10001,
  NOT_FOUND = 10002,
  CONFLICT = 10003,
  UNSUPPORTED_MEDIA = 10004,
  INVALID_URL = 20001,
  UNSUPPORTED_PLATFORM = 20002,
  PARSE_FAILED = 20003,
  PARSE_NOT_FOUND = 20004,
  PARSE_FORBIDDEN = 20005,
  PARSE_TIMEOUT = 20006,
  DOWNLOAD_FAILED = 30001,
  DISK_FULL = 30002,
  TASK_CANCELED = 30003,
  INVALID_TASK_STATE = 30004,
  QUEUE_FULL = 30005,
  MATERIAL_NOT_FOUND = 40001,
  FILE_MISSING = 40002,
  CATEGORY_NOT_FOUND = 40003,
  TAG_CONFLICT = 40004,
  INVALID_PATH = 40005,
  TOOL_UNAVAILABLE = 50001,
  MEDIA_PROCESS_FAILED = 50002,
  INVALID_TIME_RANGE = 50003,
  BACKUP_FAILED = 60001,
  PATH_NOT_WRITABLE = 70001,
  UPDATE_CHECK_FAILED = 70002,
  INTERNAL_ERROR = 90001,
}
