/**
 * 系统与合规 System（API.md 第五章）
 */
import { api, buildParams } from './http'
import type {
  DependencyInfo,
  Disclaimer,
  DisclaimerAcceptPayload,
  DisclaimerAcceptResult,
  HealthResult,
  UpdateCheckResult,
  VersionResult,
} from '@/types/system'

export const systemApi = {
  /** GET /system/health 服务健康与依赖探测 */
  health: () => api.get<HealthResult>('/system/health', undefined, { silent: true }),

  /** GET /system/version */
  version: () => api.get<VersionResult>('/system/version', undefined, { silent: true }),

  /** GET /system/check-update 手动触发版本检测（结果缓存 6 小时） */
  checkUpdate: (force = false) =>
    api.get<UpdateCheckResult>('/system/check-update', buildParams({ force }), {
      timeout: 30_000,
      silent: true,
    }),

  /** GET /system/disclaimer 版权免责声明 */
  disclaimer: () => api.get<Disclaimer>('/system/disclaimer', undefined, { silent: true }),

  /** POST /system/disclaimer/accept 确认声明 */
  acceptDisclaimer: (payload: DisclaimerAcceptPayload) =>
    api.post<DisclaimerAcceptResult>('/system/disclaimer/accept', payload),

  /** POST /system/pick-path 弹出系统目录/文件选择对话框，返回绝对路径 */
  pickPath: (mode: 'directory' | 'file' | 'files' = 'directory', initialDir?: string) =>
    api.post<{ canceled: boolean; paths: string[] }>(
      '/system/pick-path',
      { mode, initial_dir: initialDir ?? null },
      { timeout: 300_000 },
    ),

  /** 依赖清单快捷断言 */
  hasDependency: (list: DependencyInfo[], key: string) =>
    list.some((d) => d.key === key && d.available),
}

export type { DependencyInfo }
