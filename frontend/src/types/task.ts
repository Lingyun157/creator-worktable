/**
 * 任务中心类型（API.md 4.3 / 第八章 / 第十七章）
 */
import type { TaskStatus, TaskType } from './common'

/** 任务产出结果，按类型不同字段不同 */
export interface TaskResult {
  /** download / convert / trim / extract_audio / compress / crop_cover */
  material_ids?: number[]
  output_paths?: string[]
  file_size?: number
  /** compress 额外字段 */
  compression_ratio?: number
  /** subtitle */
  subtitle_path?: string
  language?: string
  segments?: number
  text_preview?: string
  /** backup */
  backup_id?: number
  target_path?: string
  file_count?: number
  total_size?: number
  /** dedup_scan */
  group_count?: number
  duplicate_count?: number
  wasted_bytes?: number
  /** duration 工具批量统计 */
  items?: DurationStatItem[]
  /**
   * 模拟模式标记（API.md 附录 B.2）：模拟模式下下载任务会成功结束但不产生文件，
   * 此时 material_ids / output_paths 为空数组，message 给出说明。
   */
  is_mock?: boolean
  message?: string
}

export interface DurationStatItem {
  material_id: number
  title?: string
  duration: number
  size: number
  resolution?: string | null
  media_type?: string
  ok?: boolean
  error?: string | null
  /** 首页/工具提交时可能省略 */
  [key: string]: unknown
}

/** 任务实体 */
export interface Task {
  id: string
  type: TaskType
  status: TaskStatus
  progress: number
  title: string
  params: Record<string, unknown>
  result: TaskResult | null
  error_code: number | null
  error_message: string | null
  retry_count: number
  max_retries: number
  /** 瞬时速度（字节/秒），非下载类为 null */
  speed: number | null
  downloaded_bytes: number | null
  total_bytes: number | null
  /** 预计剩余秒数 */
  eta: number | null
  material_id: number | null
  ref_id: number | null
  parent_task_id: string | null
  celery_id: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
  /** task.finished 事件附带的总耗时（秒） */
  duration?: number | null
}

/** 任务列表查询参数 */
export interface TaskListQuery {
  page?: number
  page_size?: number
  type?: TaskType[]
  status?: TaskStatus[]
  ref_id?: number
  keyword?: string
  active_only?: boolean
}

/** 任务状态统计 */
export interface TaskSummary {
  pending: number
  queued: number
  running: number
  paused: number
  success: number
  failed: number
  canceled: number
  active: number
  max_concurrent: number
}

/** 任务控制接口返回 */
export interface TaskControlResult {
  id: string
  status: TaskStatus
}

/** 清理终态任务 */
export interface ClearFinishedPayload {
  statuses: TaskStatus[]
  older_than_days?: number | null
}

/* ---------------- WebSocket 事件（第十七章） ---------------- */

export type WsEventName =
  | 'snapshot'
  | 'task.created'
  | 'task.progress'
  | 'task.finished'
  | 'task.failed'
  | 'task.canceled'
  | 'ping'
  | 'pong'

/** 增量事件 data（字段为可选，按事件类型出现） */
export interface WsTaskPatch {
  id: string
  type?: TaskType
  status?: TaskStatus
  progress?: number
  speed?: number | null
  downloaded_bytes?: number | null
  total_bytes?: number | null
  eta?: number | null
  title?: string
  material_id?: number | null
  ref_id?: number | null
  result?: TaskResult | null
  error_code?: number | null
  error_message?: string | null
  retry_count?: number
  duration?: number | null
}

export interface WsMessage {
  event: WsEventName
  ts: number
  data?: { tasks?: Task[]; client_ts?: number } & Partial<WsTaskPatch>
}

/** 客户端 → 服务端指令 */
export interface WsSubscribe {
  action: 'subscribe' | 'unsubscribe' | 'ping'
  task_ids?: string[]
  types?: TaskType[]
  all?: boolean
  ts?: number
}

/** WebSocket 连接状态 */
export type WsStatus = 'connecting' | 'open' | 'closed' | 'reconnecting'
