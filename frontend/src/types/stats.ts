/**
 * 首页统计 类型（API.md 第十六章）
 */
import type { MediaType, Platform } from './common'
import type { Material } from './material'
import type { Task } from './task'

export interface DashboardStats {
  materials: {
    total: number
    size: number
    duration: number
    today_added: number
  }
  downloads: {
    total: number
    today: number
    success_rate: number
    failed: number
  }
  tasks: {
    active: number
    queued: number
    running: number
    paused: number
    failed: number
  }
  storage: {
    library_size: number
    temp_size: number
    disk_free: number
    usage_percent: number
  }
  by_platform: Array<{ platform: Platform; count: number; size: number }>
  by_media_type: Array<{ media_type: MediaType; count: number }>
  recent_tasks: Task[]
  recent_materials: Material[]
  duplicates: {
    group_count: number
    duplicate_count: number
    wasted_bytes: number
  }
  missing_count: number
  notices: DashboardNotice[]
}

/** 提醒项，action 为可跳转的前端路由 */
export interface DashboardNotice {
  level: 'info' | 'warning' | 'error' | 'success'
  code: string
  message: string
  action?: string | null
}

export type TrendMetric = 'download' | 'material' | 'size'

export interface TrendItem {
  date: string
  download_count: number
  material_count: number
  size: number
}

export interface TrendResult {
  metric: TrendMetric
  days: number
  items: TrendItem[]
  total: number
}

export interface ActivityItem {
  id: number
  action: string
  title: string
  detail: string
  target_type: string
  target_id: number | null
  created_at: string
}

export interface ActivityResult {
  items: ActivityItem[]
}
