/**
 * 素材库 Materials + 查重 Dedup（API.md 第九、十章）
 */
import { api, apiUrl, buildParams } from './http'
import type { EditorTarget } from '@/types/common'
import type {
  AuthorItem,
  DedupCleanPayload,
  DedupCleanResult,
  DuplicateListQuery,
  DuplicateListResult,
  DuplicateMergePayload,
  DuplicateMergeResult,
  DuplicateScanPayload,
  DuplicateScanResult,
  ExportToEditorResult,
  Material,
  MaterialBatchPayload,
  MaterialBatchResult,
  MaterialImportPayload,
  MaterialImportResult,
  MaterialListQuery,
  MaterialListResult,
  MaterialPatch,
  MaterialPathInfo,
  MaterialUploadImportPayload,
  MaterialUploadImportResult,
  MaterialStats,
  OpenFolderResult,
  ScanDirPayload,
  ScanDirResult,
  VerifyResult,
} from '@/types/material'

export const materialApi = {
  /** GET /materials 素材列表与检索（含 facets） */
  list: (query: MaterialListQuery = {}) =>
    api.get<MaterialListResult>('/materials', buildParams(query)),

  /** GET /materials/{id} */
  detail: (id: number) => api.get<Material>(`/materials/${id}`),

  /** PATCH /materials/{id} 局部更新 */
  update: (id: number, patch: MaterialPatch) => api.patch<Material>(`/materials/${id}`, patch),

  /** DELETE /materials/{id} */
  remove: (id: number, deleteFile = false) =>
    api.delete<{ deleted: boolean; file_deleted: boolean }>(`/materials/${id}`, {
      delete_file: deleteFile,
    }),

  /** POST /materials/batch 批量操作 */
  batch: (payload: MaterialBatchPayload) =>
    api.post<MaterialBatchResult>('/materials/batch', payload),

  /** POST /materials/import 导入本地素材（异步任务） */
  import: (payload: MaterialImportPayload) =>
    api.post<MaterialImportResult>('/materials/import', payload),

  /** POST /materials/import-uploads 导入拖放上传的暂存文件 */
  importUploads: (payload: MaterialUploadImportPayload) =>
    api.post<MaterialUploadImportResult>('/materials/import-uploads', payload, {
      timeout: 300_000,
    }),

  /** POST /materials/scan-dir 导入前预扫描（不写库） */
  scanDir: (payload: ScanDirPayload) =>
    api.post<ScanDirResult>('/materials/scan-dir', payload, { timeout: 120_000 }),

  /** GET /materials/{id}/path 绝对路径 */
  path: (id: number) => api.get<MaterialPathInfo>(`/materials/${id}/path`),

  /** POST /materials/{id}/open-folder */
  openFolder: (id: number) => api.post<OpenFolderResult>(`/materials/${id}/open-folder`),

  /** POST /materials/{id}/copy-path */
  copyPath: (id: number) =>
    api.post<{ copied: boolean; path: string }>(`/materials/${id}/copy-path`),

  /** POST /materials/{id}/export-to-editor 导入剪辑软件 */
  exportToEditor: (id: number, target: EditorTarget, draftName?: string) =>
    api.post<ExportToEditorResult>(`/materials/${id}/export-to-editor`, {
      target,
      draft_name: draftName ?? null,
    }),

  /** GET /materials/authors 作者聚合（筛选下拉） */
  authors: (keyword?: string, limit = 50) =>
    api.get<{ items: AuthorItem[] }>('/materials/authors', buildParams({ keyword, limit }), {
      silent: true,
    }),

  /** GET /materials/stats 素材统计 */
  stats: () => api.get<MaterialStats>('/materials/stats'),

  /** POST /materials/verify 校验文件存在性 */
  verify: (ids: number[] = []) =>
    api.post<VerifyResult>('/materials/verify', { ids }, { timeout: 180_000 }),

  /** 图片素材直接使用的缩略图地址 */
  thumbnailUrl: (id: number, w = 320, h = 180) => apiUrl(`/materials/${id}/thumbnail`, { w, h }),

  /** 图片素材原图地址 */
  imageUrl: (id: number) => apiUrl(`/materials/${id}/stream`),

  /** 视频/音频在线预览地址（支持 HTTP Range） */
  streamUrl: (id: number, download = false) =>
    apiUrl(`/materials/${id}/stream`, download ? { download: true } : undefined),
}

export const dedupApi = {
  /** POST /materials/duplicates/scan 触发重复检测（异步任务） */
  scan: (payload: DuplicateScanPayload) =>
    api.post<DuplicateScanResult>('/materials/duplicates/scan', payload),

  /** GET /materials/duplicates 重复分组列表 */
  list: (query: DuplicateListQuery = {}) =>
    api.get<DuplicateListResult>('/materials/duplicates', buildParams(query)),

  /** POST /materials/duplicates/merge 手动合并 */
  merge: (payload: DuplicateMergePayload) =>
    api.post<DuplicateMergeResult>('/materials/duplicates/merge', {
      delete_files: false,
      merge_tags: true,
      ...payload,
    }),

  /** POST /materials/dedup/clean 一键清理（默认 dry_run） */
  clean: (payload: DedupCleanPayload) =>
    api.post<DedupCleanResult>('/materials/dedup/clean', { dry_run: true, ...payload }),
}
