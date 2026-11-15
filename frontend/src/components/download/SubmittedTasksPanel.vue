<script setup lang="ts">
/**
 * 本次提交的任务小面板：实时进度来自 taskStore（WebSocket），支持暂停/继续/取消/重试
 */
import TaskProgress from '@/components/TaskProgress.vue'
import TaskControlButtons from '@/components/TaskControlButtons.vue'
import type { Task } from '@/types/task'

defineProps<{ tasks: Task[] }>()

const emit = defineEmits<{ 'open-records': [] }>()
</script>

<template>
  <section class="wt-card stp">
    <header class="wt-card__header">
      <div class="wt-card__title">
        本次提交的任务
      </div>
      <div class="stp__actions">
        <span class="text-xs text-muted">共 {{ tasks.length }} 个任务</span>
        <el-button link type="primary" size="small" @click="emit('open-records')">查看全部记录</el-button>
      </div>
    </header>

    <div class="wt-card__body">
      <ul class="stp__list">
        <li v-for="task in tasks" :key="task.id" class="stp__task">
          <div class="stp__main">
            <div class="stp__title ellipsis" :title="task.title">{{ task.title }}</div>
            <div class="stp__meta mono">{{ task.id }}</div>
          </div>
          <div class="stp__progress">
            <TaskProgress :task-id="task.id" :task="task" size="mini" />
          </div>
          <TaskControlButtons :task-id="task.id" :status="task.status" />
        </li>
      </ul>
    </div>
  </section>
</template>

<style scoped>
.stp__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.stp__list {
  display: flex;
  flex-direction: column;
}

.stp__task {
  display: flex;
  align-items: center;
  gap: var(--sp-4);
  padding: var(--sp-3) 0;
}

.stp__task + .stp__task {
  border-top: 1px solid var(--border-light);
}

.stp__main {
  flex: 1;
  min-width: 0;
}

.stp__title {
  font-size: 13px;
  font-weight: 500;
}

.stp__meta {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.stp__progress {
  width: 200px;
  flex-shrink: 0;
}

@media (max-width: 720px) {
  .stp__task {
    flex-wrap: wrap;
  }
  .stp__progress {
    width: 100%;
  }
}
</style>
