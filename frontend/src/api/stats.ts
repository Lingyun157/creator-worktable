/**
 * 首页统计 Stats（API.md 第十六章）
 */
import { api, buildParams } from './http'
import type { ActivityResult, DashboardStats, TrendMetric, TrendResult } from '@/types/stats'

export const statsApi = {
  /** GET /stats/dashboard 首页总览聚合 */
  dashboard: () => api.get<DashboardStats>('/stats/dashboard'),

  /** GET /stats/trend 下载/入库趋势（days 1~90） */
  trend: (days = 7, metric: TrendMetric = 'download') =>
    api.get<TrendResult>('/stats/trend', buildParams({ days, metric }), { silent: true }),

  /** GET /stats/activity 最近操作动态 */
  activity: (limit = 10) =>
    api.get<ActivityResult>('/stats/activity', buildParams({ limit }), { silent: true }),
}
