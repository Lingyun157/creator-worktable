<script setup lang="ts">
/**
 * 活跃任务面板（下载记录页）
 *
 * 数据来源：
 * 1. `GET /tasks?active_only=true`（taskApi.active）首次拉取，并 mergeTasks 进 store；
 * 2. `taskStore.subscribeAllTasks(true)` 让 WebSocket 推送全部任务事件（API.md 17.2）；
 * 3. WebSocket 断开时降级为每 3 秒轮询 `taskStore.fetchActive()`，onUnmounted 清理定时器。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { taskApi } from '@/api'
import { useTaskStore } from '@/stores'
import EmptyState from '@/components/EmptyState.vue'
import TaskProgress from '@/components/TaskProgress.vue'
import TaskControlButtons from '@/components/TaskControlButtons.vue'
import { formatRelativeTime, truncate } from '@/utils/format'
import { TASK_TYPE_LABELS, type Task, type TaskType } from '@/types'

const emit = defineEmits<{
  /** 点击任务卡片：请求定位到对应下载记录 */
  (e: 'locate', refId: number): void
  /** 活跃任务集合发生变化（有任务结束），请求刷新列表与统计 */
  (e: 'changed'): void
}>()

const taskStore = useTaskStore()

/** 断线降级轮询间隔 */
const POLL_INTERVAL = 3000

const loading = ref(true)
const error = ref('')

let pollTimer: ReturnType<typeof setInterval> | null = null
/** 上一轮活跃任务 id，用于识别任务结束 */
let lastActiveIds: string[] = []

/** 面板数据以 store 为准（WebSocket 增量会实时更新） */
const tasks = computed<Task[]>(() => taskStore.activeTasks)

/** 首次 / 手动拉取（REST 兜底） */
async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await taskApi.active(50, true)
    taskStore.mergeTasks(res.items)
    lastActiveIds = res.items.map((t) => t.id)
  } catch (e) {
    error.value = (e as Error).message || '活跃任务加载失败'
  } finally {
    loading.value = false
  }
}

function stopPoll() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

async function pollOnce() {
  const list = await taskStore.fetchActive()
  const ids = list.map((t) => t.id)
  // 有任务从活跃集合中消失 => 已进入终态，通知父级刷新记录与统计
  if (lastActiveIds.some((id) => !ids.includes(id))) emit('changed')
  lastActiveIds = ids
}

function startPoll() {
  if (pollTimer) return
  pollTimer = setInterval(() => void pollOnce(), POLL_INTERVAL)
}

function typeLabel(type: TaskType): string {
  return TASK_TYPE_LABELS[type] ?? type
}

function onLocate(task: Task) {
  if (task.ref_id === null || task.ref_id === undefined) return
  emit('locate', task.ref_id)
}

function onTaskChanged() {
  void load()
  emit('changed')
}

watch(
  () => taskStore.isConnected,
  (online) => {
    if (online) stopPoll()
    else startPoll()
  },
)

onMounted(async () => {
  taskStore.subscribeAllTasks(true)
  await load()
  if (!taskStore.isConnected) startPoll()
})

onUnmounted(() => {
  stopPoll()
  // 离开页面时退订「全部任务」，否则服务端仍持续向该连接推送全部事件，
  // 且 store.subscribeAll 状态与实际不符（无谓带宽 + 状态失真）
  if (taskStore.subscribeAll) taskStore.subscribeAllTasks(false)
})
</script>

<template>
  <section class="active-panel wt-card">
    <div class="wt-card__header">
      <div class="wt-card__title">
        <el-icon :class="{ 'is-spin': tasks.length > 0 }">
          <Loading v-if="tasks.length" />
          <CircleCheck v-else />
        </el-icon>
        <span>进行中的任务</span>
        <el-tag v-if="tasks.length" size="small" type="primary" effect="light">
          {{ tasks.length }}
        </el-tag>
      </div>

      <div class="panel-status" :class="taskStore.isConnected ? 'is-online' : 'is-offline'">
        <span class="panel-status__dot" />
        <span class="panel-status__text">
          {{ taskStore.isConnected ? '实时推送已连接' : '实时推送已断开 · 3 秒轮询兜底' }}
        </span>
        <el-button
          v-if="!taskStore.isConnected"
          size="small"
          text
          type="primary"
          @click="taskStore.reconnectNow()"
        >
          重新连接
        </el-button>
      </div>
    </div>

    <div class="wt-card__body">
      <EmptyState v-if="loading && tasks.length === 0" loading title="正在加载活跃任务" />

      <EmptyState
        v-else-if="error && tasks.length === 0"
        error
        icon="WarningFilled"
        title="活跃任务加载失败"
        :description="error"
      >
        <el-button size="small" @click="load()">重试</el-button>
      </EmptyState>

      <EmptyState
        v-else-if="tasks.length === 0"
        size="small"
        icon="CircleCheck"
        title="当前没有进行中的任务"
        description="在「视频下载」页提交任务后，这里会实时显示进度"
      />

      <div v-else class="task-list">
        <article
          v-for="t in tasks"
          :key="t.id"
          class="task-card"
          :class="{ 'is-locatable': t.ref_id !== null && t.ref_id !== undefined }"
          @click="onLocate(t)"
        >
          <div class="task-card__main">
            <div class="task-card__head">
              <span class="task-card__title ellipsis" :title="t.title">{{ t.title }}</span>
              <el-tag size="small" effect="plain" class="nowrap">{{ typeLabel(t.type) }}</el-tag>
            </div>

            <TaskProgress
              :task-id="t.id"
              :task="t"
              :progress="t.progress"
              :status="t.status"
              size="mini"
            />

            <div class="task-card__meta">
              <span>{{ formatRelativeTime(t.created_at) }}创建</span>
              <span v-if="t.retry_count > 0">已重试 {{ t.retry_count }} 次</span>
              <span class="mono">{{ truncate(t.id, 14) }}</span>
              <span v-if="t.ref_id !== null && t.ref_id !== undefined" class="task-card__link">
                点击定位记录
              </span>
            </div>
          </div>

          <div class="task-card__actions" @click.stop>
            <TaskControlButtons :task-id="t.id" :status="t.status" @changed="onTaskChanged" />
          </div>
        </article>
      </div>
    </div>
  </section>
</template>

<style scoped>
.panel-status {
  display: inline-flex;
  align-items: center;
  gap: var(--sp-2);
  padding: 4px 10px;
  border-radius: var(--r-full);
  background: var(--bg-sunken);
  color: var(--text-secondary);
  white-space: nowrap;
}

.panel-status__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent-emerald);
  box-shadow: 0 0 0 3px var(--accent-emerald-soft);
}

.panel-status.is-offline {
  background: var(--accent-amber-soft);
  color: var(--accent-amber);
}

.panel-status.is-offline .panel-status__dot {
  background: var(--accent-amber);
  box-shadow: 0 0 0 3px var(--accent-amber-soft);
}

.panel-status__text {
  font-size: 12px;
}

.is-spin {
  animation: ap-spin 1.4s linear infinite;
}

@keyframes ap-spin {
  to {
    transform: rotate(360deg);
  }
}

.task-list {
  display: grid;
  gap: var(--sp-3);
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
}

.task-card {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  transition: border-color var(--dur-fast) var(--ease-out),
    box-shadow var(--dur-fast) var(--ease-out), transform var(--dur-fast) var(--ease-out);
}

.task-card.is-locatable {
  cursor: pointer;
}

.task-card.is-locatable:hover {
  border-color: var(--brand-primary-fade);
  box-shadow: var(--shadow-sm);
  transform: translateY(-1px);
}

.task-card__main {
  flex: 1;
  min-width: 0;
}

.task-card__head {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-bottom: var(--sp-2);
}

.task-card__title {
  flex: 1;
  min-width: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.task-card__meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--sp-3);
  margin-top: 6px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.task-card__link {
  color: var(--brand-primary);
}

.task-card__actions {
  flex-shrink: 0;
}
</style>
