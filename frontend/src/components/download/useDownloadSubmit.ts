/**
 * 下载提交 composable：单条走 POST /downloads，多条走 POST /downloads/batch
 * 提交成功后订阅 WebSocket 任务进度并跳转下载记录页（任务列表页同样订阅）
 */
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { downloadApi } from '@/api'
import { useTaskStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import { batchDefaults, buildBatchItem, buildPayload, describeError } from './helpers'
import type { DownloadFormState, ParseEntry } from './types'
import type { DownloadCreateResult } from '@/types/download'
import type { Task } from '@/types/task'

const SUBMIT_STORAGE_KEY = 'wt-download-submitted'

export function useDownloadSubmit(getForm: () => DownloadFormState) {
  const router = useRouter()
  const taskStore = useTaskStore()

  const submitting = ref(false)
  const submitError = ref('')
  const submittedIds = ref<string[]>([])

  /** 本次提交的任务（实时进度来自 taskStore，缺失的尚未推送） */
  const submittedTasks = computed(() =>
    submittedIds.value
      .map((id) => taskStore.getTask(id))
      .filter((task): task is Task => Boolean(task)),
  )

  function persistSubmitted() {
    try {
      sessionStorage.setItem(SUBMIT_STORAGE_KEY, JSON.stringify(submittedIds.value.slice(-50)))
    } catch {
      /* 隐私模式下写入失败可忽略 */
    }
  }

  /** 恢复本会话已提交的任务 id，返回下载页仍能看到进度 */
  function restoreSubmitted() {
    try {
      const raw = sessionStorage.getItem(SUBMIT_STORAGE_KEY)
      if (!raw) return
      const parsed: unknown = JSON.parse(raw)
      if (Array.isArray(parsed)) {
        submittedIds.value = parsed.filter((id): id is string => typeof id === 'string')
      }
    } catch {
      /* 缓存损坏时忽略 */
    }
  }

  function onSubmitted(result: DownloadCreateResult) {
    const ids = result.task_ids ?? []
    taskStore.subscribe(ids)
    for (const task of result.tasks ?? []) {
      taskStore.patchTask({ id: task.id, status: task.status, title: task.title })
    }
    submittedIds.value = Array.from(new Set([...ids, ...submittedIds.value]))
    persistSubmitted()
    const position = result.queue_position ? `，当前排队第 ${result.queue_position} 位` : ''
    ElMessage.success(`已创建 ${result.total || ids.length} 个下载任务${position}`)
    void router.push('/records')
  }

  /** 提交下载：单条链接用 /downloads（可带命名模板与合集选集），多条用 /downloads/batch */
  async function submit(entries: ParseEntry[]) {
    if (entries.length === 0) {
      ElMessage.warning('没有可下载的解析结果，请先解析链接')
      return
    }
    submitting.value = true
    submitError.value = ''
    try {
      const form = getForm()
      const result =
        entries.length === 1
          ? await downloadApi.create(buildPayload(entries[0], form), makeIdempotencyKey())
          : await downloadApi.createBatch(
              { items: entries.map((entry) => buildBatchItem(entry, form)), defaults: batchDefaults(form) },
              makeIdempotencyKey(),
            )
      onSubmitted(result)
    } catch (error) {
      // 全局提示已由 http 拦截器弹出，这里保留页面错误态
      submitError.value = describeError(error).message
    } finally {
      submitting.value = false
    }
  }

  restoreSubmitted()

  return { submitting, submitError, submittedTasks, submittedIds, submit, goRecords: () => router.push('/records') }
}
