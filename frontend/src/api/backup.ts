/**
 * 备份 Backups（API.md 第十四章）
 */
import { api, buildParams } from './http'
import type { PageResult } from '@/types/common'
import type { BackupCreatePayload, BackupCreateResult, BackupRecord } from '@/types/system'

export interface BackupListQuery {
  page?: number
  page_size?: number
  status?: string
}

export const backupApi = {
  /** POST /backups 一键打包备份（异步任务） */
  create: (payload: BackupCreatePayload) => api.post<BackupCreateResult>('/backups', payload),

  /** GET /backups 备份记录分页列表 */
  list: (query: BackupListQuery = {}) =>
    api.get<PageResult<BackupRecord>>('/backups', buildParams(query), { silent: true }),

  /** GET /backups/{id} */
  detail: (id: number) => api.get<BackupRecord>(`/backups/${id}`),

  /** POST /backups/{id}/open-folder */
  openFolder: (id: number) => api.post<{ opened: boolean; path: string }>(`/backups/${id}/open-folder`),

  /** DELETE /backups/{id} */
  remove: (id: number, deleteFile = false) =>
    api.delete<{ deleted: boolean; file_deleted: boolean }>(`/backups/${id}`, {
      delete_file: deleteFile,
    }),
}
