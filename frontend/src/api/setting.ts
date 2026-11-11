/**
 * 设置 Settings（API.md 第十五章）
 */
import { api, buildParams } from './http'
import type {
  AppSettings,
  CleanupPayload,
  CleanupResult,
  NamingPreviewQuery,
  NamingPreviewResult,
  SettingsPatch,
  StorageStats,
  StorageValidatePayload,
  StorageValidateResult,
} from '@/types/system'

export const settingApi = {
  /** GET /settings 全部设置项当前生效值 */
  all: () => api.get<AppSettings>('/settings'),

  /** PUT /settings 局部更新（null 表示恢复默认值） */
  update: (patch: SettingsPatch) => api.put<AppSettings>('/settings', patch),

  /** 皮肤切换专用：后端不可用时静默降级为本机选择，不弹全局错误提示 */
  updateQuiet: (patch: SettingsPatch) =>
    api.put<AppSettings>('/settings', patch, { silent: true }),

  /** POST /settings/reset 重置（keys 为空表示全部重置） */
  reset: (keys: string[] = []) => api.post<AppSettings>('/settings/reset', { keys }),

  /** POST /settings/storage/validate 路径可用性校验 */
  validateStorage: (payload: StorageValidatePayload) =>
    api.post<StorageValidateResult>('/settings/storage/validate', {
      create: true,
      ...payload,
    }),

  /** GET /settings/storage/stats 存储占用与构成 */
  storageStats: () => api.get<StorageStats>('/settings/storage/stats', undefined, { silent: true }),

  /** POST /settings/cleanup 数据清理（默认 dry_run） */
  cleanup: (payload: CleanupPayload) =>
    api.post<CleanupResult>('/settings/cleanup', { dry_run: true, ...payload }, { timeout: 180_000 }),

  /** GET /settings/naming-preview 命名模板实时预览 */
  namingPreview: (query: NamingPreviewQuery) =>
    api.get<NamingPreviewResult>(
      '/settings/naming-preview',
      buildParams(query as unknown as Record<string, unknown>),
      { silent: true },
    ),

  buildParams,
}
