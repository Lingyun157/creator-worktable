/**
 * 下载记录操作（API.md 7.6 ~ 7.9）
 *
 * - useDeleteConfirm：删除前的二次确认，内置"同时删除本地文件"复选框
 * - useRecordActions：行级操作（重试 / 打开文件夹 / 重新入库 / 删除）
 */
import { h, ref, type Ref } from 'vue'
import { ElCheckbox, ElMessageBox } from 'element-plus'
import { downloadApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useTaskStore } from '@/stores'
import { maskPath, truncate } from '@/utils/format'
import type { DownloadRecord } from '@/types'

export interface UseRecordActionsOptions {
  /** 当前页记录（删除最后一条时回退上一页） */
  records: Ref<DownloadRecord[]>
  /** 当前页码 */
  page: Ref<number>
  /** 重新加载当前页 */
  load: () => Promise<void>
  /** 数据发生变化（删除 / 重试 / 入库），通知父级刷新统计 */
  onMutated: () => void
}

/**
 * 删除确认框：内置"同时删除本地文件"选项
 * 删除本地文件不可恢复，API.md 7.8 要求必须二次确认
 */
export function useDeleteConfirm() {
  /** 删除确认框里"同时删除本地文件"的勾选结果 */
  const deleteFileChecked = ref(false)

  async function confirmDelete(title: string): Promise<boolean> {
    deleteFileChecked.value = false
    try {
      await ElMessageBox({
        title: '删除下载记录',
        type: 'warning',
        confirmButtonText: '确定删除',
        cancelButtonText: '取消',
        message: () =>
          h('div', [
            h(
              'p',
              { style: 'margin:0 0 12px;line-height:1.6;color:var(--text-secondary)' },
              title,
            ),
            h(
              ElCheckbox,
              {
                modelValue: deleteFileChecked.value,
                'onUpdate:modelValue': (v: string | number | boolean) => {
                  deleteFileChecked.value = Boolean(v)
                },
              },
              () => '同时删除本地文件（不可恢复）',
            ),
          ]),
      })
    } catch {
      return false
    }
    return true
  }

  return { deleteFileChecked, confirmDelete }
}

export function useRecordActions(options: UseRecordActionsOptions) {
  const { records, page, load, onMutated } = options
  const taskStore = useTaskStore()
  const { deleteFileChecked, confirmDelete } = useDeleteConfirm()

  /** 行内正在执行的记录 id（按钮 loading / 禁用依据） */
  const busyId = ref<number | null>(null)

  async function retryRecord(record: DownloadRecord) {
    if (busyId.value !== null) return
    busyId.value = record.id
    try {
      const res = await downloadApi.retry(record.id)
      notifySuccess('已重新加入下载队列')
      // 订阅新任务，进度通过 WebSocket 实时回传
      taskStore.subscribe([res.task_id])
      taskStore.patchTask({ id: res.task_id, status: res.status, ref_id: record.id })
      void load()
      onMutated()
    } finally {
      busyId.value = null
    }
  }

  async function openFolder(record: DownloadRecord) {
    busyId.value = record.id
    try {
      const res = await downloadApi.openFolder(record.id)
      notifySuccess(`已在文件管理器中定位（${maskPath(res.path)}）`)
    } finally {
      busyId.value = null
    }
  }

  async function addToLibrary(record: DownloadRecord) {
    busyId.value = record.id
    try {
      const res = await downloadApi.addToLibrary(record.id)
      notifySuccess(`已入库，素材 ID：${res.material_id}`)
      void load()
      onMutated()
    } finally {
      busyId.value = null
    }
  }

  async function removeRecord(record: DownloadRecord) {
    const ok = await confirmDelete(`确定删除「${truncate(record.title, 30)}」的下载记录吗？`)
    if (!ok) return
    const deleteFile = deleteFileChecked.value
    busyId.value = record.id
    try {
      const res = await downloadApi.remove(record.id, deleteFile)
      notifySuccess(res.file_deleted ? '记录与本地文件已删除' : '记录已删除')
      if (records.value.length === 1 && page.value > 1) page.value -= 1
      else void load()
      onMutated()
    } finally {
      busyId.value = null
    }
  }

  return { busyId, retryRecord, openFolder, addToLibrary, removeRecord }
}
