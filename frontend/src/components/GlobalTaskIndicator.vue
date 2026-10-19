<script setup lang="ts">
/**
 * 顶部栏全局任务进度指示器：活跃任务数 + 悬浮面板（API.md 8.1 active_only）
 */
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useTaskStore } from '@/stores'
import TaskProgress from './TaskProgress.vue'
import TaskControlButtons from './TaskControlButtons.vue'
import { TASK_TYPE_LABELS } from '@/types/common'
import { formatRelativeTime } from '@/utils/format'

const router = useRouter()
const taskStore = useTaskStore()
const panelVisible = ref(false)

const activeTasks = computed(() => taskStore.activeTasks)
const activeCount = computed(() => taskStore.activeCount)

/** 面板最多展示 6 条，其余引导到任务中心 */
const visibleTasks = computed(() => activeTasks.value.slice(0, 6))

const overflowCount = computed(() => Math.max(0, activeTasks.value.length - visibleTasks.value.length))

const connectionText = computed(() => {
  switch (taskStore.status) {
    case 'open':
      return '实时推送已连接'
    case 'connecting':
      return '正在连接推送服务…'
    case 'reconnecting':
      return `连接中断，第 ${taskStore.reconnectAttempt} 次重连中…`
    default:
      return '推送服务未连接'
  }
})

const connectionTone = computed(() => {
  if (taskStore.status === 'open') return 'ok'
  if (taskStore.status === 'connecting') return 'pending'
  return 'bad'
})

/** 有活跃任务自动刷新兜底（WS 不可用时也能看到进度） */
watch(
  () => taskStore.isConnected,
  (connected) => {
    if (!connected) void taskStore.fetchActive()
  },
)

function goRecords() {
  panelVisible.value = false
  void router.push('/records')
}

function onTaskChanged() {
  // TaskControlButtons 已更新 store，这里刷新一次列表兜底
  void taskStore.fetchActive()
}
</script>

<template>
  <el-popover
    v-model:visible="panelVisible"
    placement="bottom-end"
    :width="380"
    trigger="click"
    popper-class="task-indicator-popper"
  >
    <template #reference>
      <button class="task-indicator" :class="{ 'is-active': activeCount > 0 }">
        <span class="task-indicator__text">
          <transition name="pop-num" mode="out-in">
            <span class="task-indicator__count" :key="activeCount">{{ activeCount }}</span>
          </transition>
          <span class="task-indicator__label">活跃任务</span>
        </span>
      </button>
    </template>

    <div class="task-panel">
      <div class="task-panel__head">
        <div>
          <div class="task-panel__title">任务中心</div>
          <div class="task-panel__conn" :class="`is-${connectionTone}`">
            <span class="dot" />{{ connectionText }}
          </div>
        </div>
        <el-button v-if="!taskStore.isConnected" size="small" text @click="taskStore.reconnectNow()">
          重新连接
        </el-button>
      </div>

      <div v-if="activeCount > 0" class="task-panel__overall">
        <div class="flex-between text-xs text-secondary mb-2">
          <span>整体进度</span>
          <span class="mono">{{ taskStore.overallProgress.toFixed(1) }}%</span>
        </div>
        <el-progress
          :percentage="taskStore.overallProgress"
          :stroke-width="5"
          :show-text="false"
          color="var(--brand-primary)"
        />
        <div class="task-panel__counts">
          <span>运行 {{ taskStore.runningCount }}</span>
          <span>排队 {{ taskStore.queuedCount }}</span>
          <span>暂停 {{ taskStore.pausedCount }}</span>
        </div>
      </div>

      <div v-if="visibleTasks.length" class="task-panel__list wt-scroll">
        <div v-for="task in visibleTasks" :key="task.id" class="task-row">
          <div class="task-row__main">
            <div class="task-row__title ellipsis" :title="task.title">{{ task.title }}</div>
            <div class="task-row__meta">
              <span class="task-row__type">{{ TASK_TYPE_LABELS[task.type] ?? task.type }}</span>
              <span class="text-muted">{{ formatRelativeTime(task.created_at) }}</span>
            </div>
          </div>
          <TaskProgress :task-id="task.id" size="mini" :show-meta="false" />
          <TaskControlButtons :task-id="task.id" :status="task.status" @changed="onTaskChanged" />
        </div>

        <div v-if="overflowCount > 0" class="task-panel__more" @click="goRecords">
          还有 {{ overflowCount }} 个任务，查看全部 →
        </div>
      </div>

      <div v-else class="task-panel__empty">
        <span>当前没有进行中的任务</span>
      </div>
    </div>
  </el-popover>
</template>

<style scoped>
.task-indicator {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  height: 34px;
  padding: 0 12px 0 8px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-full);
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-family: inherit;
  cursor: pointer;
  position: relative;
  transition: all var(--dur-fast) var(--ease-out);
}

.task-indicator:hover {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
}

.task-indicator:active {
  transform: scale(0.95);
}

/* 有活跃任务：呼吸光晕，暗示「正在运转」 */
.task-indicator.is-active::before {
  content: '';
  position: absolute;
  inset: -1px;
  border-radius: inherit;
  box-shadow: 0 0 0 0 var(--brand-primary-soft);
  animation: wt-breathe 2.4s var(--ease-in-out) infinite;
  pointer-events: none;
}

.task-indicator.is-active {
  border-color: var(--brand-primary-fade);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
}

.task-indicator__text {
  display: flex;
  align-items: baseline;
  gap: 4px;
  line-height: 1;
}
.task-indicator__count {
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.task-indicator__label {
  font-size: 11.5px;
  color: var(--text-muted);
}
.task-indicator.is-active .task-indicator__label {
  color: inherit;
  opacity: 0.8;
}

/* ---------------- 数字弹跳 ---------------- */
.pop-num-enter-active {
  transition: transform 0.32s var(--ease-spring), opacity 0.2s var(--ease-out);
}
.pop-num-leave-active {
  transition: transform 0.16s var(--ease-out), opacity 0.16s var(--ease-out);
}
.pop-num-enter-from {
  opacity: 0;
  transform: translateY(7px) scale(0.55);
}
.pop-num-leave-to {
  opacity: 0;
  transform: translateY(-7px) scale(0.55);
}

/* ---------------- 面板 ---------------- */
.task-panel {
  margin: calc(-1 * var(--sp-1)) 0;
}

.task-panel__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-3);
  padding-bottom: var(--sp-3);
  border-bottom: 1px solid var(--border-light);
}

.task-panel__title {
  font-size: 14px;
  font-weight: 600;
}

.task-panel__conn {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
  font-size: 11.5px;
  color: var(--text-muted);
}
.task-panel__conn .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-muted);
}
.task-panel__conn.is-ok .dot {
  background: var(--accent-emerald);
}
.task-panel__conn.is-pending .dot {
  background: var(--accent-amber);
}
.task-panel__conn.is-bad .dot {
  background: var(--accent-rose);
}

.task-panel__overall {
  padding: var(--sp-3) 0;
  border-bottom: 1px solid var(--border-light);
}

.task-panel__counts {
  display: flex;
  gap: var(--sp-4);
  margin-top: var(--sp-2);
  font-size: 11.5px;
  color: var(--text-muted);
}

.task-panel__list {
  max-height: 320px;
  padding-top: var(--sp-2);
}

.task-row {
  display: grid;
  grid-template-columns: 1fr;
  gap: var(--sp-2);
  padding: var(--sp-3) 0;
  border-bottom: 1px dashed var(--border-light);
}
.task-row:last-child {
  border-bottom: none;
}

.task-row__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.task-row__meta {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: 2px;
  font-size: 11.5px;
}

.task-row__type {
  padding: 1px 6px;
  border-radius: var(--r-xs);
  background: var(--bg-sunken);
  color: var(--text-secondary);
}

.task-panel__more {
  padding: var(--sp-3) 0 0;
  text-align: center;
  font-size: 12px;
  color: var(--brand-primary);
  cursor: pointer;
}
.task-panel__more:hover {
  text-decoration: underline;
}

.task-panel__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-6) 0 var(--sp-4);
  color: var(--text-muted);
  font-size: 13px;
}
</style>
