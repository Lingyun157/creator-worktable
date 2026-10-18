/**
 * 任务中心 Store：WebSocket 连接管理 + 任务进度 map + 活跃任务派生
 *
 * 断线重连按 1s / 2s / 4s / 8s / 10s（上限）指数退避（API.md 17.4）。
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { ElMessage } from 'element-plus'
import { taskApi, wsUrl } from '@/api'
import type { Task, WsStatus, WsTaskPatch } from '@/types/task'
import type { TaskStatus } from '@/types/common'
import { TASK_STATUS_LABELS } from '@/types/common'
import {
  BACKOFF,
  IDLE_TIMEOUT,
  PING_INTERVAL,
  createPlaceholderTask,
  dispatchWsMessage,
  isActiveStatus,
  isTerminalStatus,
  stripUndefined,
} from './taskHelpers'

export const useTaskStore = defineStore('task', () => {
  /* ---------------- state ---------------- */
  /** 任务进度 map：id -> Task */
  const tasks = ref<Record<string, Task>>({})
  /** WebSocket 连接状态 */
  const status = ref<WsStatus>('closed')
  /** 已重连次数 */
  const reconnectAttempt = ref(0)
  /** 最近一次收到消息的时间戳 */
  const lastMessageAt = ref(0)
  /** 主动订阅的 task_id 集合 */
  const subscribedIds = ref<string[]>([])
  /** 是否订阅全部任务（任务中心页使用） */
  const subscribeAll = ref(false)
  /** 最近一次终态事件（供页面监听后刷新列表） */
  const lastTerminal = ref<{ task: Task; event: string; at: number } | null>(null)
  /** 终态事件计数，页面 watch 它即可触发刷新 */
  const terminalRevision = ref(0)
  /** 最近一次错误 */
  const lastError = ref<string | null>(null)

  /* ---------------- 内部句柄（非响应式） ---------------- */
  let socket: WebSocket | null = null
  /** 连接代号：每次新建连接自增，onclose/onopen 只处理属于自己的那次，
   *  避免旧连接的异步关闭事件把新连接的句柄清掉、造成双连接泄漏 */
  let socketToken = 0
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null
  let pingTimer: ReturnType<typeof setInterval> | null = null
  let idleTimer: ReturnType<typeof setInterval> | null = null
  let manualClose = false

  /* ---------------- getters ---------------- */
  const taskList = computed(() => Object.values(tasks.value))

  /** 活跃任务（pending / queued / running / paused） */
  const activeTasks = computed(() =>
    taskList.value
      .filter((t) => isActiveStatus(t.status))
      // 防御：极端情况下仍可能拿到缺 created_at 的任务（如旧版本快照遗留），
      // 空串兜底避免 localeCompare 抛 TypeError 导致整个 computed 崩溃
      .sort((a, b) => (b.created_at ?? '').localeCompare(a.created_at ?? '')),
  )

  const activeCount = computed(() => activeTasks.value.length)

  const runningCount = computed(
    () => taskList.value.filter((t) => t.status === 'running').length,
  )

  const queuedCount = computed(
    () => taskList.value.filter((t) => t.status === 'queued' || t.status === 'pending').length,
  )

  const pausedCount = computed(() => taskList.value.filter((t) => t.status === 'paused').length)

  /** 活跃任务总体进度（0~100），无活跃任务时为 0 */
  const overallProgress = computed(() => {
    const list = activeTasks.value
    if (list.length === 0) return 0
    const sum = list.reduce((acc, t) => acc + (Number(t.progress) || 0), 0)
    return Number((sum / list.length).toFixed(1))
  })

  const isConnected = computed(() => status.value === 'open')

  /* ---------------- 工具方法 ---------------- */

  /** 合并一个增量补丁到本地任务 map */
  function patchTask(patch: WsTaskPatch) {
    if (!patch?.id) return
    const prev = tasks.value[patch.id]
    const next: Task = prev
      ? { ...prev, ...stripUndefined(patch) }
      : createPlaceholderTask(patch)
    tasks.value = { ...tasks.value, [patch.id]: next }
  }

  /** 写入终态事件，通知订阅方刷新 */
  function markTerminal(id: string, event: string) {
    const task = tasks.value[id]
    if (!task) return
    lastTerminal.value = { task, event, at: Date.now() }
    terminalRevision.value += 1
    if (event === 'task.failed') {
      ElMessage({
        message: `任务失败：${task.error_message || task.title || id}`,
        type: 'error',
        duration: 5000,
        showClose: true,
      })
    }
    // 终态任务在 60s 后从任务表中移除，避免长期占用内存
    // （旧实现只做了 tasks.value = {...tasks.value} 触发响应的空操作，并未删除）
    setTimeout(() => {
      const cur = tasks.value[id]
      if (cur && isTerminalStatus(cur.status)) {
        const next = { ...tasks.value }
        delete next[id]
        tasks.value = next
      }
    }, 60_000)
  }

  /* ---------------- WebSocket 生命周期 ---------------- */

  function send(payload: Record<string, unknown>) {
    if (socket && socket.readyState === WebSocket.OPEN) {
      try {
        socket.send(JSON.stringify(payload))
      } catch {
        /* 忽略发送失败，等待重连 */
      }
    }
  }

  function handleMessage(raw: MessageEvent) {
    lastMessageAt.value = Date.now()
    dispatchWsMessage(String(raw.data), {
      getTasks: () => tasks.value,
      setTasks: (next) => {
        tasks.value = next
      },
      send,
      onTerminal: markTerminal,
    })
  }

  /** 重连前重新下发订阅，避免重连后丢失进度 */
  function replaySubscriptions() {
    if (subscribedIds.value.length > 0) {
      send({ action: 'subscribe', task_ids: subscribedIds.value })
    }
    if (subscribeAll.value) {
      send({ action: 'subscribe', all: true })
    }
  }

  function scheduleReconnect() {
    if (manualClose) return
    if (reconnectTimer) return
    const delay = BACKOFF[Math.min(reconnectAttempt.value, BACKOFF.length - 1)]
    reconnectAttempt.value += 1
    status.value = 'reconnecting'
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null
      connect()
    }, delay)
  }

  function clearTimers() {
    if (pingTimer) {
      clearInterval(pingTimer)
      pingTimer = null
    }
    if (idleTimer) {
      clearInterval(idleTimer)
      idleTimer = null
    }
    if (reconnectTimer) {
      clearTimeout(reconnectTimer)
      reconnectTimer = null
    }
  }

  function connect() {
    if (typeof WebSocket === 'undefined') return
    if (socket && (socket.readyState === WebSocket.OPEN || socket.readyState === WebSocket.CONNECTING)) {
      return
    }
    manualClose = false
    status.value = reconnectAttempt.value > 0 ? 'reconnecting' : 'connecting'
    lastError.value = null

    const token = ++socketToken
    try {
      socket = new WebSocket(wsUrl('/ws/tasks'))
    } catch (e) {
      lastError.value = (e as Error).message
      scheduleReconnect()
      return
    }

    socket.onopen = () => {
      // 已被更新的连接取代（reconnectNow 场景），忽略旧连接的事件
      if (token !== socketToken) return
      status.value = 'open'
      reconnectAttempt.value = 0
      lastMessageAt.value = Date.now()
      replaySubscriptions()

      pingTimer = setInterval(() => {
        send({ action: 'ping', ts: Math.floor(Date.now() / 1000) })
      }, PING_INTERVAL)

      // 30s 未收到任何消息则主动重连（API.md 17.4）
      idleTimer = setInterval(() => {
        if (Date.now() - lastMessageAt.value > IDLE_TIMEOUT) {
          try {
            socket?.close()
          } catch {
            /* noop */
          }
        }
      }, 10_000)
    }

    socket.onmessage = handleMessage

    socket.onerror = () => {
      if (token !== socketToken) return
      lastError.value = '任务推送连接异常'
    }

    socket.onclose = () => {
      // 关键：旧连接的关闭事件可能在新连接建立之后才异步触发。
      // 若不比对代号，这里会把新连接的 socket 句柄清成 null 并额外触发一次
      // 重连，最终同时存在多条 WebSocket（旧连接成为孤儿，心跳/空闲监控失效）。
      if (token !== socketToken) return
      if (pingTimer) clearInterval(pingTimer)
      if (idleTimer) clearInterval(idleTimer)
      pingTimer = null
      idleTimer = null
      socket = null
      if (manualClose) {
        status.value = 'closed'
        return
      }
      scheduleReconnect()
    }
  }

  function disconnect() {
    manualClose = true
    clearTimers()
    reconnectAttempt.value = 0
    if (socket) {
      try {
        socket.close()
      } catch {
        /* noop */
      }
      socket = null
    }
    status.value = 'closed'
  }

  /** 手动触发一次重连（顶部指示器点击可调用） */
  function reconnectNow() {
    manualClose = true
    clearTimers()
    // 作废旧连接：其 onclose 会在新连接建立后才异步触发，
    // 靠 socketToken 比对让它安全退场，不清句柄、不额外重连
    socketToken += 1
    if (socket) {
      try {
        socket.close()
      } catch {
        /* noop */
      }
      socket = null
    }
    manualClose = false
    reconnectAttempt.value = 0
    connect()
  }

  /* ---------------- 订阅管理 ---------------- */
  function subscribe(taskIds: string[]) {
    const ids = taskIds.filter(Boolean)
    if (ids.length === 0) return
    const merged = Array.from(new Set([...subscribedIds.value, ...ids])).slice(-500)
    subscribedIds.value = merged
    send({ action: 'subscribe', task_ids: ids })
  }

  function unsubscribe(taskIds: string[]) {
    const ids = taskIds.filter(Boolean)
    if (ids.length === 0) return
    subscribedIds.value = subscribedIds.value.filter((id) => !ids.includes(id))
    send({ action: 'unsubscribe', task_ids: ids })
  }

  function subscribeAllTasks(all: boolean) {
    subscribeAll.value = all
    send({ action: 'subscribe', all })
  }

  /* ---------------- REST 兜底 ---------------- */

  /** 通过 REST 拉取活跃任务（WS 不可用时兜底） */
  async function fetchActive(silent = true): Promise<Task[]> {
    try {
      const res = await taskApi.active(50, silent)
      const next = { ...tasks.value }
      for (const t of res.items) next[t.id] = t
      tasks.value = next
      return res.items
    } catch {
      return []
    }
  }

  /** 合并一批 REST 拿到的任务（列表页调用，保证进度列有值） */
  function mergeTasks(list: Task[]) {
    if (!list?.length) return
    const next = { ...tasks.value }
    for (const t of list) {
      if (t?.id) next[t.id] = { ...(next[t.id] ?? ({} as Task)), ...t }
    }
    tasks.value = next
  }

  /** 取任务，缺失时返回 undefined */
  function getTask(id: string): Task | undefined {
    return tasks.value[id]
  }

  /** 已订阅任务 + 给定 id 的实时进度，用于表格内联进度条 */
  function progressOf(id: string, fallback = 0): number {
    return tasks.value[id]?.progress ?? fallback
  }

  function statusOf(id: string, fallback: TaskStatus): TaskStatus {
    return tasks.value[id]?.status ?? fallback
  }

  /** 清理本地任务缓存中的终态项 */
  function pruneTerminal(keepMs = 120_000) {
    const now = Date.now()
    const next: Record<string, Task> = {}
    for (const [id, t] of Object.entries(tasks.value)) {
      if (!isTerminalStatus(t.status)) {
        next[id] = t
        continue
      }
      const ts = new Date(t.finished_at ?? t.created_at).getTime()
      if (Number.isNaN(ts) || now - ts < keepMs) next[id] = t
    }
    tasks.value = next
  }

  function statusLabel(s: TaskStatus) {
    return TASK_STATUS_LABELS[s] ?? s
  }

  return {
    // state
    tasks,
    status,
    reconnectAttempt,
    lastMessageAt,
    subscribedIds,
    subscribeAll,
    lastTerminal,
    terminalRevision,
    lastError,
    // getters
    taskList,
    activeTasks,
    activeCount,
    runningCount,
    queuedCount,
    pausedCount,
    overallProgress,
    isConnected,
    // actions
    connect,
    disconnect,
    reconnectNow,
    subscribe,
    unsubscribe,
    subscribeAllTasks,
    fetchActive,
    mergeTasks,
    getTask,
    progressOf,
    statusOf,
    patchTask,
    pruneTerminal,
    statusLabel,
  }
})
