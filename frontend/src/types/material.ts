/**
 * 素材库 / 分类 / 标签 / 查重 类型（API.md 4.2 / 4.5 / 4.6 / 第九~十二章）
 */
import type {
  BatchAction,
  CommonQuery,
  DupStrategy,
  ImportMode,
  MaterialStatus,
  MediaType,
  PageQuery,
  Platform,
  QualityCode,
} from './common'

/** 标签 */
export interface Tag {
  id: number
  name: string
  color: string
  use_count?: number
  created_at?: string
}

/** 素材 */
export interface Material {
  id: number
  title: string
  author: string | null
  platform: Platform
  media_type: MediaType
  file_path: string
  file_name: string
  file_size: number
  ext: string
  duration: number | null
  width: number | null
  height: number | null
  quality: QualityCode | null
  cover_path: string | null
  cover_url: string | null
  category_id: number | null
  category_name: string | null
  tags: Tag[]
  notes: string | null
  source_url: string | null
  source_id: string | null
  fingerprint: string | null
  status: MaterialStatus
  is_duplicate: boolean
  duplicate_group_id: string | null
  created_at: string
  updated_at: string
  downloaded_at: string | null
}

/** 分类（树形） */
export interface Category {
  id: number
  name: string
  slug: string
  parent_id: number | null
  color: string
  icon?: string | null
  is_system: boolean
  sort_order: number
  /** 直属素材数 */
  material_count: number
  /** 含子孙分类 */
  total_count: number
  children: Category[]
}

/** 素材列表查询参数 */
export interface MaterialListQuery extends PageQuery, CommonQuery {
  category_id?: number | null
  include_subcategory?: boolean
  tag_ids?: number[]
  tag_names?: string[]
  media_type?: MediaType[]
  platform?: Platform[]
  author?: string
  quality?: QualityCode
  min_duration?: number
  max_duration?: number
  status?: MaterialStatus
  only_duplicate?: boolean
}

/** 素材列表 facets */
export interface MaterialFacets {
  platforms: Array<{ value: Platform; count: number }>
  media_types: Array<{ value: MediaType; count: number }>
  total_size: number
}

export interface MaterialListResult {
  items: Material[]
  total: number
  page: number
  page_size: number
  pages: number
  facets?: MaterialFacets
}

/** 素材局部更新载荷 */
export interface MaterialPatch {
  title?: string
  author?: string
  category_id?: number | null
  notes?: string
  tag_ids?: number[]
  tags?: string[]
}

/** 批量操作载荷 */
export interface MaterialBatchPayload {
  ids: number[]
  action: BatchAction
  tag_ids?: number[]
  category_id?: number | null
  delete_file?: boolean
}

export interface MaterialBatchResult {
  affected: number
  failed: Array<{ id: number; reason: string }>
}

/** 导入本地素材 */
export interface MaterialImportPayload {
  paths: string[]
  recursive?: boolean
  mode?: ImportMode
  category_id?: number | null
  tags?: string[]
  skip_duplicate?: boolean
}

export interface MaterialImportResult {
  task_ids: string[]
  scanned: number
  message: string
}

/** 统一拖放上传通道的暂存文件入库 */
export interface MaterialUploadImportPayload {
  upload_ids: string[]
  mode?: 'copy' | 'move'
  category_id?: number | null
  tags?: string[]
  skip_duplicate?: boolean
  /** true 时同步入库并直接返回 material_ids（工具素材选择器用） */
  wait?: boolean
}

export interface MaterialUploadImportResult {
  task_ids: string[]
  scanned?: number
  message: string
  material_ids?: number[]
  imported?: number
  skipped?: number
}

/** 预扫描 */
export interface ScanDirPayload {
  path: string
  recursive?: boolean
}

export interface ScanDirItem {
  path: string
  name: string
  size: number
  ext: string
  media_type: MediaType
  supported: boolean
  is_duplicate: boolean
  duration?: number | null
}

export interface ScanDirResult {
  path: string
  total_files: number
  supported: number
  unsupported: number
  total_size: number
  duplicated: number
  truncated?: boolean
  items: ScanDirItem[]
}

/** 素材快捷复用 */
export interface MaterialPathInfo {
  id: number
  file_path: string
  exists: boolean
  size: number
}

export interface OpenFolderResult {
  opened: boolean
  path: string
}

export interface ExportToEditorResult {
  target: string
  draft_path: string
  imported: boolean
  fallback?: boolean
}

/** 作者聚合 */
export interface AuthorItem {
  name: string
  count: number
}

/** 素材统计 */
export interface MaterialStats {
  total: number
  total_size: number
  total_duration: number
  by_media_type: Record<string, number>
  by_platform: Record<string, number>
  by_quality: Record<string, number>
  duplicate_count: number
  duplicate_wasted_bytes: number
  missing_count: number
  top_tags: Array<{ id: number; name: string; count: number }>
}

/** 文件校验 */
export interface VerifyResult {
  checked: number
  missing: Array<{ id: number; file_path: string }>
  marked: number
}

/* ---------------- 查重（第十章） ---------------- */

export interface DuplicateScanPayload {
  scope: 'all' | 'category' | 'ids'
  category_id?: number | null
  ids?: number[]
}

export interface DuplicateScanResult {
  task_id: string
  status: string
}

/** 重复组内的素材摘要 */
export interface DuplicateMaterialBrief {
  id: number
  title: string
  file_path: string
  file_size: number
  width: number | null
  height: number | null
  quality: QualityCode | null
  created_at: string
  recommended_keep: boolean
}

export interface DuplicateGroup {
  group_id: string
  fingerprint: string
  count: number
  wasted_bytes: number
  recommended_keep_id: number
  materials: DuplicateMaterialBrief[]
}

export interface DuplicateListQuery extends PageQuery {
  strategy?: DupStrategy
}

export interface DuplicateListResult {
  items: DuplicateGroup[]
  total: number
  page: number
  page_size: number
  pages: number
  total_wasted_bytes: number
}

export interface DuplicateMergePayload {
  keep_id: number
  remove_ids: number[]
  delete_files?: boolean
  merge_tags?: boolean
}

export interface DuplicateMergeResult {
  kept_id: number
  removed_count: number
  freed_bytes: number
  merged_tags: string[]
}

export interface DedupCleanPayload {
  strategy: DupStrategy
  scope: 'all' | 'category' | 'ids'
  category_id?: number | null
  delete_files?: boolean
  dry_run?: boolean
}

export interface DedupCleanResult {
  dry_run: boolean
  group_count: number
  will_remove: number
  will_free_bytes: number
  items: Array<{ keep_id: number; remove_ids: number[]; freed_bytes: number }>
}
