<script setup lang="ts">
/**
 * 任务控制按钮组：暂停 / 继续 / 取消 / 重试 / 删除
 * 依据任务状态机（API.md 2.6）决定按钮可用性
 * Apple 风：无图标，文字胶囊按钮
 */
import { computed, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { taskApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useTaskStore } from '@/stores'
import type { TaskStatus } from '@/types'

const props = withDefaults(
  defineProps<{
    taskId: string
    status: TaskStatus
    size?: 'small' | 'default'
    /** 是否显示删除按钮 */
    deletable?: boolean
  }>(),
  { size: 'small', deletable: false },
)

const emit = defineEmits<{
  (e: 'changed', status?: TaskStatus): void
  (e: 'deleted'): void
}>()

const taskStore = useTaskStore()
const busy = ref(false)

/** 当前状态（优先取实时状态） */
const currentStatus = computed<TaskStatus>(
  () => taskStore.getTask(props.taskId)?.status ?? props.status,
)

const canPause = computed(() => ['queued', 'running'].includes(currentStatus.value))
const canResume = computed(() => currentStatus.value === 'paused')
const canCancel = computed(() =>
  ['pending', 'queued', 'running', 'paused'].includes(currentStatus.value),
)
const canRetry = computed(() => ['success', 'failed', 'canceled'].includes(currentStatus.value))

async function run(action: 'pause' | 'resume' | 'cancel' | 'retry') {
  if (busy.value) return
  busy.value = true
  try {
    if (action === 'cancel') {
      await ElMessageBox.confirm('取消后该任务的临时文件将被清理，确定取消吗？', '取消任务', {
        type: 'warning',
        confirmButtonText: '确定取消',
        cancelButtonText: '再想想',
      })
    }
    const res = await taskApi[action](props.taskId)
    const labels = { pause: '已暂停', resume: '已重新入队', cancel: '已取消', retry: '已重新入队' }
    notifySuccess(labels[action])
    taskStore.patchTask({ id: props.taskId, status: res.status })
    emit('changed', res.status)
  } catch (e) {
    // 用户主动关闭确认框时不提示；接口错误已由拦截器统一提示
    if (e === 'cancel' || e === 'close') return
  } finally {
    busy.value = false
  }
}

async function remove() {
  try {
    await ElMessageBox.confirm('删除该任务记录？此操作不可恢复。', '删除任务', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  if (busy.value) return
  busy.value = true
  try {
    await taskApi.remove(props.taskId)
    notifySuccess('任务记录已删除')
    emit('deleted')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="task-actions">
    <el-button v-if="canPause" :size="size" :disabled="busy" @click="run('pause')">暂停</el-button>
    <el-button v-if="canResume" :size="size" type="primary" :disabled="busy" @click="run('resume')">
      继续
    </el-button>
    <el-button v-if="canRetry" :size="size" :disabled="busy" @click="run('retry')">重试</el-button>
    <el-button v-if="canCancel" :size="size" :disabled="busy" @click="run('cancel')">取消</el-button>
    <el-button v-if="deletable" :size="size" type="danger" plain :disabled="busy" @click="remove">
      删除
    </el-button>
  </div>
</template>

<style scoped>
.task-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  flex-wrap: wrap;
}

.task-actions :deep(.el-button) {
  margin-left: 0;
}
</style>
