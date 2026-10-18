<script setup lang="ts">
/**
 * 任务进度组件：表格内联 / 卡片内联两用的紧凑进度展示
 * 实时数据来自 taskStore（WebSocket），fallback 为传入的静态值
 */
import { computed } from 'vue'
import { useTaskStore } from '@/stores'
import { formatBytes, formatEta, formatSpeed } from '@/utils/format'
import type { Task, TaskStatus } from '@/types'

const props = withDefaults(
  defineProps<{
    /** 任务 ID（用于从 store 取实时进度） */
    taskId?: string
    /** 静态兜底进度 */
    progress?: number
    /** 静态兜底状态 */
    status?: TaskStatus
    /** 完整任务对象（优先级低于 taskId 实时数据） */
    task?: Task | null
    /** 显示尺寸 */
    size?: 'mini' | 'default'
    /** 是否显示速度 / 剩余时间等元信息 */
    showMeta?: boolean
    /** 是否显示百分比文字 */
    showLabel?: boolean
  }>(),
  {
    taskId: '',
    progress: 0,
    status: 'queued',
    task: null,
    size: 'default',
    showMeta: true,
    showLabel: true,
  },
)

const taskStore = useTaskStore()

/** 实时任务：优先 store，其次 props.task */
const liveTask = computed<Task | null>(() => {
  if (props.taskId) {
    const t = taskStore.getTask(props.taskId)
    if (t) return t
  }
  return props.task ?? null
})

const currentProgress = computed(() => {
  const p = liveTask.value?.progress ?? props.progress ?? 0
  return Math.max(0, Math.min(100, Number(p) || 0))
})

const currentStatus = computed<TaskStatus>(
  () => liveTask.value?.status ?? props.status ?? 'queued',
)

const isTerminal = computed(() =>
  ['success', 'failed', 'canceled'].includes(currentStatus.value),
)

const barStatus = computed<'success' | 'warning' | 'exception' | undefined>(() => {
  switch (currentStatus.value) {
    case 'success':
      return 'success'
    case 'failed':
      return 'exception'
    case 'paused':
      return 'warning'
    case 'canceled':
      return 'warning'
    default:
      return undefined
  }
})

const barColor = computed(() => {
  switch (currentStatus.value) {
    case 'running':
      return 'var(--brand-primary)'
    case 'paused':
      return 'var(--accent-amber)'
    case 'success':
      return 'var(--accent-emerald)'
    case 'failed':
      return 'var(--accent-rose)'
    default:
      return 'var(--text-muted)'
  }
})

const metaText = computed(() => {
  const t = liveTask.value
  if (!t) return ''
  const parts: string[] = []
  if (t.status === 'running') {
    if (t.speed) parts.push(formatSpeed(t.speed))
    if (t.downloaded_bytes && t.total_bytes) {
      parts.push(`${formatBytes(t.downloaded_bytes, 0)} / ${formatBytes(t.total_bytes, 0)}`)
    }
    if (t.eta) parts.push(`剩余 ${formatEta(t.eta)}`)
  } else if (t.status === 'paused') {
    parts.push('已暂停')
  } else if (t.status === 'failed' && t.retry_count > 0) {
    parts.push(`已重试 ${t.retry_count}/${t.max_retries} 次`)
  }
  return parts.join(' · ')
})
</script>

<template>
  <div class="task-progress" :class="`task-progress--${size}`">
    <div v-if="showLabel" class="task-progress__head">
      <span class="task-progress__value" :style="{ color: barColor }">
        {{ isTerminal && currentStatus === 'success' ? '完成' : `${currentProgress.toFixed(1)}%` }}
      </span>
      <span class="task-progress__status">{{ taskStore.statusLabel(currentStatus) }}</span>
    </div>

    <el-progress
      :percentage="currentProgress"
      :status="barStatus"
      :stroke-width="size === 'mini' ? 4 : 6"
      :show-text="false"
      :color="barColor"
    />

    <div v-if="showMeta && metaText" class="task-progress__meta">{{ metaText }}</div>
  </div>
</template>

<style scoped>
.task-progress {
  min-width: 130px;
}

.task-progress__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-2);
  margin-bottom: 4px;
}

.task-progress__value {
  font-size: 12.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}

.task-progress__status {
  font-size: 11.5px;
  color: var(--text-muted);
}

.task-progress__meta {
  margin-top: 4px;
  font-size: 11.5px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.task-progress--mini .task-progress__value {
  font-size: 11.5px;
}
</style>
