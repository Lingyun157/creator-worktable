<script setup lang="ts">
/**
 * 首页「最近任务」卡片：进度实时来自 WebSocket（taskStore）
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import TaskProgress from '../TaskProgress.vue'
import TaskControlButtons from '../TaskControlButtons.vue'
import EmptyState from '../EmptyState.vue'
import { useTaskStore } from '@/stores'
import { TASK_STATUS_LABELS, TASK_TYPE_LABELS } from '@/types/common'
import type { Task } from '@/types'
import { formatRelativeTime } from '@/utils/format'

const props = defineProps<{
  tasks: Task[]
  loading?: boolean
}>()

const emit = defineEmits<{
  (e: 'changed'): void
}>()

const router = useRouter()
const taskStore = useTaskStore()

/** 用 store 里的实时数据覆盖静态快照 */
const items = computed(() =>
  (props.tasks ?? []).map((t) => {
    const live = taskStore.getTask(t.id)
    return live ? { ...t, ...live } : t
  }),
)

function statusTone(status: Task['status']) {
  switch (status) {
    case 'success':
      return 'success'
    case 'failed':
      return 'danger'
    case 'running':
      return 'primary'
    case 'paused':
      return 'warning'
    default:
      return 'info'
  }
}
</script>

<template>
  <div class="recent-tasks">
    <EmptyState
      v-if="loading"
      size="small"
      loading
      title="加载中"
    />

    <EmptyState
      v-else-if="items.length === 0"
      size="small"
      icon="Tickets"
      title="暂无任务记录"
      description="在「视频下载」提交链接后，任务会实时出现在这里"
    >
      <el-button size="small" type="primary" @click="router.push('/download')">
        去下载素材
      </el-button>
    </EmptyState>

    <div v-else class="recent-tasks__list">
      <div v-for="task in items" :key="task.id" class="rt-row">
        <div class="rt-row__head">
          <span class="rt-row__title ellipsis" :title="task.title">{{ task.title }}</span>
          <el-tag size="small" :type="statusTone(task.status)" effect="light">
            {{ TASK_STATUS_LABELS[task.status] ?? task.status }}
          </el-tag>
        </div>

        <div class="rt-row__meta">
          <span class="rt-row__type">{{ TASK_TYPE_LABELS[task.type] ?? task.type }}</span>
          <span class="text-muted">{{ formatRelativeTime(task.created_at) }}</span>
        </div>

        <TaskProgress
          :task-id="task.id"
          :task="task"
          size="mini"
          :show-meta="task.status === 'running'"
        />

        <div v-if="task.error_message" class="rt-row__error ellipsis" :title="task.error_message">
          <el-icon><WarningFilled /></el-icon>{{ task.error_message }}
        </div>

        <TaskControlButtons :task-id="task.id" :status="task.status" @changed="emit('changed')" />
      </div>
    </div>
  </div>
</template>

<style scoped>
.recent-tasks__list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.rt-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding-bottom: var(--sp-4);
  border-bottom: 1px dashed var(--border-light);
}
.rt-row:last-child {
  padding-bottom: 0;
  border-bottom: none;
}

.rt-row__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.rt-row__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  min-width: 0;
}

.rt-row__meta {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 11.5px;
}

.rt-row__type {
  padding: 1px 6px;
  border-radius: var(--r-xs);
  background: var(--bg-sunken);
  color: var(--text-secondary);
  font-size: 11px;
}

.rt-row__error {
  display: flex;
  align-items: center;
  gap: 4px;
  font-size: 11.5px;
  color: var(--accent-rose);
}
</style>
