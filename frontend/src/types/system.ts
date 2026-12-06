/**
 * 系统 / 设置 / 备份 类型（API.md 第五、十四、十五章 + 附录）
 */
import type { BackupFormat, BackupScope, SkinId, ThemeMode } from './common'

/* ---------------- AI 智能成片（Agent） ---------------- */

/** 全能模型服务商（决定协议与默认 Base URL） */
export type AgentLLMProvider =
  | 'anthropic'
  | 'openai'
  | 'deepseek'
  | 'moonshot'
  | 'dashscope'
  | 'zhipu'
  | 'custom'

/** 图片模型服务商 */
export type AgentImageProvider = 'openai' | 'dashscope' | 'siliconflow' | 'custom'

/* ---------------- 系统健康（5.1） ---------------- */

export interface DependencyInfo {
  key: string
  name: string
  available: boolean
  version: string | null
  path: string | null
  required: boolean
  hint: string
}

export interface HealthResult {
  status: string
  version: string
  uptime: number
  mock_mode: boolean
  dependencies: DependencyInfo[]
  task_broker: string
  db: {
    path: string
    size: number
    alembic_version: string
  }
}

export interface VersionResult {
  version: string
  build: string
  python: string
  platform: string
}

export interface UpdateCheckResult {
  current_version: string
  latest_version: string
  has_update: boolean
  release_notes: string
  download_url: string | null
  published_at: string | null
  checked_at: string
}

export interface Disclaimer {
  version: string
  title: string
  content: string
  accepted: boolean
  accepted_at: string | null
}

export interface DisclaimerAcceptPayload {
  version: string
  accepted: boolean
}

export interface DisclaimerAcceptResult {
  accepted: boolean
  accepted_at: string
}

/* ---------------- 备份（第十四章） ---------------- */

export interface BackupCreatePayload {
  scope: BackupScope
  category_ids?: number[]
  material_ids?: number[]
  target_path?: string
  format?: BackupFormat
  include_meta?: boolean
  compress_level?: number
  skip_duplicate?: boolean
}

export interface BackupCreateResult {
  task_id: string
  backup_id: number
  status: string
  estimated_files: number
  estimated_size: number
}

export interface BackupRecord {
  id: number
  task_id: string
  scope: BackupScope
  format: BackupFormat
  category_ids: number[]
  target_path: string
  file_count: number
  total_size: number
  compressed_size: number
  status: string
  error_message: string | null
  is_mock: boolean
  created_at: string
  finished_at: string | null
}

/* ---------------- 设置（第十五章） ---------------- */

/**
 * 设置项字典（附录）。
 * 后端返回的是扁平键值对，且可能新增键，故用索引签名兜底。
 */
export interface AppSettings {
  'storage.download_dir': string
  'storage.organize_by_platform': boolean
  'storage.category_subdir': boolean
  'storage.temp_dir': string
  'download.default_quality': string
  'download.default_media_type': string
  'download.max_concurrent': number
  'download.retry_times': number
  'download.retry_delay': number
  'download.timeout': number
  'download.naming_template': string
  'download.auto_add_to_library': boolean
  'download.remove_watermark': boolean
  'download.user_agent': string | null
  'download.cookie_bilibili': string | null
  'download.cookie_douyin': string | null
  'library.default_category_id': number
  'library.auto_scan_on_start': boolean
  'tools.ffmpeg_path': string | null
  'tools.yt_dlp_path': string | null
  /** 抖音开放 CLI 可执行文件；留空回退到 D:/douyin-open-cli/bin/douyin-open-cli.exe */
  'tools.douyin_cli_path': string | null
  'tools.output_dir': string
  'tools.hardware_accel': boolean
  'tools.subtitle_model': string
  'backup.default_target': string
  'backup.format': BackupFormat
  'system.theme': ThemeMode
  /** 界面皮肤预设（前端运行时可即时切换，后端仅作持久化） */
  'system.skin': SkinId
  'system.language': string
  'system.auto_check_update': boolean
  'system.update_url': string
  'system.keep_task_days': number
  'compliance.disclaimer_accepted': boolean
  'compliance.disclaimer_version': string | null
  /** AI 智能成片：全能模型 */
  'agent.llm_provider': AgentLLMProvider
  'agent.llm_base_url': string | null
  'agent.llm_api_key': string | null
  'agent.llm_model': string
  'agent.llm_max_tokens': number
  'agent.llm_temperature': number
  /** AI 智能成片：图片模型 */
  'agent.image_provider': AgentImageProvider
  'agent.image_base_url': string | null
  'agent.image_api_key': string | null
  'agent.image_model': string
  'agent.image_size': string
  'agent.image_reuse_llm_key': boolean
  /** AI 智能成片：渲染环境 */
  'agent.node_path': string | null
  'agent.npm_path': string | null
  /** 安装 Remotion 依赖的 npm 源，留空跟随系统配置 */
  'agent.npm_registry': string | null
  'agent.remotion_dir': string | null
  'agent.allow_write_tools': boolean
  'agent.knowledge_dirs': string | null
  /** 后端附带的元信息 */
  _meta?: { updated_at: string; customized: string[] }
  [key: string]: unknown
}

/** PUT /settings 载荷：仅传要改的键，null 表示恢复默认值 */
export type SettingsPatch = Record<string, string | number | boolean | null>

/** 存储路径校验 */
export interface StorageValidatePayload {
  path: string
  create?: boolean
}

export interface StorageValidateResult {
  path: string
  exists: boolean
  created: boolean
  writable: boolean
  is_dir: boolean
  free_space: number | null
  error: string | null
}

/** 存储占用统计 */
export interface StorageStats {
  download_dir: string
  library_size: number
  library_count: number
  temp_size: number
  cache_size: number
  disk: {
    path: string
    total: number
    used: number
    free: number
    usage_percent: number
  }
  by_category: Array<{ id: number; name: string; size: number; count: number }>
  by_platform: Record<string, number>
  by_media_type: Record<string, number>
}

/** 数据清理 */
export type CleanupTarget =
  | 'temp'
  | 'cache'
  | 'orphan_db'
  | 'missing_files'
  | 'duplicates'
  | 'old_tasks'

export interface CleanupPayload {
  targets: CleanupTarget[]
  dry_run?: boolean
}

export interface CleanupItem {
  target: CleanupTarget
  count: number
  bytes: number
  description: string
}

export interface CleanupResult {
  dry_run: boolean
  items: CleanupItem[]
  total_count: number
  total_bytes: number
}

/** 命名模板预览 */
export interface NamingPreviewQuery {
  template: string
  title?: string
  author?: string
  quality?: string
  date?: string
  platform?: string
  index?: number
}

export interface NamingPreviewResult {
  template: string
  filename: string
  valid: boolean
  unknown_placeholders: string[]
  illegal_chars_removed: string[]
}
