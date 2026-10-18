/**
 * 任务 Store 的常量与纯函数（从 taskStore.ts 拆出，保持单文件可读性）
 */
import type { Task, WsMessage, WsTaskPatch } from '@/types/task'
import type { TaskStatus } from '@/types/common'

/** 断线重连退避序列：1s / 2s / 4s / 8s，之后固定 10s 上限（API.md 17.4） */
export const BACKOFF = [1000, 2000, 4000, 8000, 10000]

/** 客户端心跳间隔 */
export const PING_INTERVAL = 30_000

/** 超过此时长未收到任何消息则主动重连 */
export const IDLE_TIMEOUT = 35_000

/** 活跃状态集合 */
export const ACTIVE_STATUSES: TaskStatus[] = ['pending', 'queued', 'running', 'paused']

/** 终态集合 */
export const TERMINAL_STATUSES: TaskStatus[] = ['success', 'failed', 'canceled']

/** 判断是否活跃状态 */
export function isActiveStatus(status: TaskStatus): boolean {
  return ACTIVE_STATUSES.includes(status)
}

/** 判断是否终态 */
export function isTerminalStatus(status: TaskStatus): boolean {
  return TERMINAL_STATUSES.includes(status)
}

/** 移除 undefined 字段，避免增量事件把已有值清空 */
export function stripUndefined(obj: object): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(obj)) {
    if (v !== undefined) out[k] = v
  }
  return out
}

/**
 * 当增量事件带来一个本地尚不存在的任务时，构造占位任务
 * （例如页面刚打开就收到 task.created）
 */
export function createPlaceholderTask(patch: WsTaskPatch): Task {
  return {
    id: patch.id,
    type: patch.type ?? 'download',
    status: patch.status ?? 'queued',
    progress: patch.progress ?? 0,
    title: patch.title ?? '任务',
    params: {},
    result: patch.result ?? null,
    error_code: patch.error_code ?? null,
    error_message: patch.error_message ?? null,
    retry_count: patch.retry_count ?? 0,
    max_retries: 2,
    speed: patch.speed ?? null,
    downloaded_bytes: patch.downloaded_bytes ?? null,
    total_bytes: patch.total_bytes ?? null,
    eta: patch.eta ?? null,
    material_id: patch.material_id ?? null,
    ref_id: patch.ref_id ?? null,
    parent_task_id: null,
    celery_id: null,
    created_at: new Date().toISOString().slice(0, 19),
    started_at: null,
    finished_at: null,
  }
}

/** 分发 WebSocket 事件所需的上下文（由 store 提供读写能力） */
export interface WsDispatchContext {
  /** 读取当前任务表 */
  getTasks: () => Record<string, Task>
  /** 写入任务表 */
  setTasks: (next: Record<string, Task>) => void
  /** 发送客户端指令（ping 等） */
  send: (payload: Record<string, unknown>) => void
  /** 任务到达终态时的回调 */
  onTerminal: (id: string, event: string) => void
}

/** 把一条增量补丁合并进任务表 */
function applyPatch(ctx: WsDispatchContext, patch: WsTaskPatch) {
  if (!patch?.id) return
  const next = { ...ctx.getTasks() }
  const prev = next[patch.id]
  next[patch.id] = prev
    ? { ...prev, ...stripUndefined(patch) }
    : createPlaceholderTask(patch)
  ctx.setTasks(next)
}

/**
 * 处理服务端推送的一条消息（API.md 17.3）
 * 纯分发逻辑，不持有任何状态，便于单独测试
 */
export function dispatchWsMessage(raw: unknown, ctx: WsDispatchContext): void {
  let msg: WsMessage
  try {
    msg = (typeof raw === 'string' ? JSON.parse(raw) : raw) as WsMessage
  } catch {
    return
  }
  if (!msg || typeof msg !== 'object') return

  switch (msg.event) {
    case 'snapshot': {
      const list = msg.data?.tasks
      if (Array.isArray(list)) {
        const next = { ...ctx.getTasks() }
        for (const t of list) {
          if (!t?.id) continue
          // 快照任务是后端 brief() 序列，只有 id/type/status/title/progress 等
          // 进度字段，没有 created_at。本地不存在时若直接用 {} 兜底拼装，
          // 会造出缺 created_at 的「半任务」，activeTasks 排序访问
          // undefined.created_at 直接抛 TypeError（组件白屏）。
          // 因此本地缺失的一律走 createPlaceholderTask 补全字段。
          next[t.id] = next[t.id]
            ? { ...next[t.id], ...stripUndefined(t as WsTaskPatch) }
            : createPlaceholderTask(t as WsTaskPatch)
        }
        ctx.setTasks(next)
      }
      break
    }
    case 'task.created':
    case 'task.progress': {
      if (msg.data) applyPatch(ctx, msg.data as WsTaskPatch)
      break
    }
    case 'task.finished': {
      applyPatch(ctx, { ...(msg.data as WsTaskPatch), status: 'success' })
      if (msg.data?.id) ctx.onTerminal(msg.data.id, 'task.finished')
      break
    }
    case 'task.failed': {
      applyPatch(ctx, { ...(msg.data as WsTaskPatch), status: 'failed' })
      if (msg.data?.id) ctx.onTerminal(msg.data.id, 'task.failed')
      break
    }
    case 'task.canceled': {
      applyPatch(ctx, { ...(msg.data as WsTaskPatch), status: 'canceled' })
      if (msg.data?.id) ctx.onTerminal(msg.data.id, 'task.canceled')
      break
    }
    case 'ping': {
      ctx.send({ action: 'ping', ts: Math.floor(Date.now() / 1000) })
      break
    }
    case 'pong':
    default:
      break
  }
}
