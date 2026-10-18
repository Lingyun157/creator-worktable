/**
 * 下载 Downloads（API.md 第七章）
 */
import { api, buildParams, type RequestConfig } from './http'
import type {
  DownloadBatchDeletePayload,
  DownloadBatchDeleteResult,
  DownloadBatchPayload,
  DownloadCreateResult,
  DownloadDeleteResult,
  DownloadListQuery,
  DownloadPayload,
  DownloadRecord,
  DownloadRetryResult,
  DownloadSummary,
} from '@/types/download'
import type { PageResult } from '@/types/common'

/** 创建下载任务支持 Idempotency-Key，避免重复点击产生重复任务 */
function idemConfig(key?: string): RequestConfig {
  return key ? { headers: { 'Idempotency-Key': key } } : {}
}

export const downloadApi = {
  /** POST /downloads 创建下载任务（含合集父子任务） */
  create: (payload: DownloadPayload, idempotencyKey?: string) =>
    api.post<DownloadCreateResult>('/downloads', payload, idemConfig(idempotencyKey)),

  /** POST /downloads/batch 批量创建下载任务（最多 100 条） */
  createBatch: (payload: DownloadBatchPayload, idempotencyKey?: string) =>
    api.post<DownloadCreateResult>('/downloads/batch', payload, idemConfig(idempotencyKey)),

  /** GET /downloads 下载记录分页列表 */
  list: (query: DownloadListQuery = {}) =>
    api.get<PageResult<DownloadRecord>>('/downloads', buildParams(query)),

  /** GET /downloads/{id} */
  detail: (id: number) => api.get<DownloadRecord>(`/downloads/${id}`),

  /** POST /downloads/{id}/retry 重新下载 */
  retry: (id: number) => api.post<DownloadRetryResult>(`/downloads/${id}/retry`),

  /** POST /downloads/{id}/open-folder 定位文件 */
  openFolder: (id: number) => api.post<{ opened: boolean; path: string }>(`/downloads/${id}/open-folder`),

  /** POST /downloads/{id}/add-to-library 补录素材库 */
  addToLibrary: (id: number) => api.post<{ material_id: number }>(`/downloads/${id}/add-to-library`),

  /** DELETE /downloads/{id} */
  remove: (id: number, deleteFile = false) =>
    api.delete<DownloadDeleteResult>(`/downloads/${id}`, { delete_file: deleteFile }),

  /** DELETE /downloads 批量删除（最多 500 条） */
  removeBatch: (payload: DownloadBatchDeletePayload) =>
    api.delete<DownloadBatchDeleteResult>('/downloads', undefined, {
      data: { delete_file: false, ...payload },
    } as RequestConfig),

  /** GET /downloads/summary 状态统计 */
  summary: () => api.get<DownloadSummary>('/downloads/summary'),
}
