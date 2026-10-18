<script setup lang="ts">
/**
 * 下载记录批量操作条：批量删除 / 批量重试 / 导出 CSV
 *
 * 选中记录由父级传入；操作成功后 emit('done')，由父级统一清空选择、刷新列表与统计。
 */
import { computed, ref } from 'vue'
import { downloadApi } from '@/api'
import { notifySuccess, notifyWarning } from '@/api/http'
import { useTaskStore } from '@/stores'
import { mapLimit } from '@/utils'
import { formatCostTime, formatDateTime } from '@/utils/format'
import {
  MEDIA_TYPE_LABELS,
  PLATFORM_LABELS,
  QUALITY_LABELS,
  TASK_STATUS_LABELS,
  type DownloadRecord,
  type MediaType,
  type Platform,
  type QualityCode,
  type TaskStatus,
} from '@/types'
import { useDeleteConfirm } from './useRecordActions'

const props = defineProps<{
  /** 当前选中的下载记录 */
  rows: DownloadRecord[]
}>()

const emit = defineEmits<{
  /** 批量操作成功：父级据此清空选择、刷新列表与统计 */
  (e: 'done'): void
  /** 取消选择 */
  (e: 'clear'): void
}>()

const taskStore = useTaskStore()
const batchBusy = ref(false)
const { deleteFileChecked, confirmDelete } = useDeleteConfirm()

const count = computed(() => props.rows.length)

/* ---------------- 展示映射（CSV 导出用） ---------------- */
function statusLabel(s: TaskStatus): string {
  return TASK_STATUS_LABELS[s] ?? s
}

function platformLabel(p: Platform): string {
  return PLATFORM_LABELS[p] ?? p
}

function mediaLabel(m: MediaType): string {
  return MEDIA_TYPE_LABELS[m] ?? m
}

function qualityLabel(q: QualityCode | null): string {
  if (!q) return '—'
  return QUALITY_LABELS[q] ?? q
}

function csvCell(value: string | number | null): string {
  const text = value === null || value === undefined ? '' : String(value)
  return `"${text.replace(/"/g, '""')}"`
}

/* ---------------- 批量操作 ---------------- */
async function batchRemove() {
  const ids = props.rows.map((r) => r.id)
  if (ids.length === 0) return
  if (ids.length > 500) {
    notifyWarning(`单次最多删除 500 条，当前已选 ${ids.length} 条`)
    return
  }
  const ok = await confirmDelete(`确定删除选中的 ${ids.length} 条下载记录吗？`)
  if (!ok) return
  batchBusy.value = true
  try {
    const res = await downloadApi.removeBatch({ ids, delete_file: deleteFileChecked.value })
    notifySuccess(
      `已删除 ${res.deleted_count} 条记录` +
        (res.file_deleted_count ? `，同时删除 ${res.file_deleted_count} 个本地文件` : ''),
    )
    emit('done')
  } finally {
    batchBusy.value = false
  }
}

async function batchRetry() {
  const rows = [...props.rows]
  if (rows.length === 0) return
  batchBusy.value = true
  try {
    // 并发上限 3，避免瞬间打满后端队列
    const taskIds = await mapLimit(rows, 3, async (row) => {
      try {
        const res = await downloadApi.retry(row.id)
        return res.task_id
      } catch {
        return null
      }
    })
    const okIds = taskIds.filter((id): id is string => typeof id === 'string')
    if (okIds.length) taskStore.subscribe(okIds)
    if (okIds.length === 0) notifyWarning('所选记录均无法重试，可能仍在运行中')
    else notifySuccess(`已提交 ${okIds.length} / ${rows.length} 个重试任务`)
    emit('done')
  } finally {
    batchBusy.value = false
  }
}

/** 导出为 CSV（纯前端 Blob，带 BOM 以兼容 Excel 中文） */
function exportCsv() {
  // 操作条仅在存在选中记录时渲染，因此导出范围即选中记录
  const rows = props.rows
  if (rows.length === 0) return
  const header = [
    '标题',
    '平台',
    '类型',
    '清晰度(实际)',
    '清晰度(请求)',
    '体积(字节)',
    '状态',
    '耗时',
    '创建时间',
    '链接',
  ]
  const lines = rows.map((r) =>
    [
      r.title,
      platformLabel(r.platform),
      mediaLabel(r.media_type),
      qualityLabel(r.quality),
      qualityLabel(r.requested_quality),
      r.file_size ?? '',
      statusLabel(r.status),
      formatCostTime(r.created_at, r.finished_at),
      formatDateTime(r.created_at),
      r.url,
    ]
      .map(csvCell)
      .join(','),
  )
  const csv = [header.map(csvCell).join(','), ...lines].join('\r\n')
  const blob = new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `下载记录_${new Date().toISOString().slice(0, 10)}.csv`
  link.click()
  URL.revokeObjectURL(url)
  notifySuccess(`已导出 ${rows.length} 条记录`)
}
</script>

<template>
  <transition name="fade-slide">
    <div v-if="count > 0" class="batch-bar">
      <span class="batch-bar__count">
        已选 <strong>{{ count }}</strong> 条
      </span>
      <el-button size="small" :loading="batchBusy" @click="batchRetry()">
        <el-icon><RefreshRight /></el-icon>
        批量重试
      </el-button>
      <el-button size="small" type="danger" plain :loading="batchBusy" @click="batchRemove()">
        <el-icon><Delete /></el-icon>
        批量删除
      </el-button>
      <el-button size="small" @click="exportCsv()">
        <el-icon><Download /></el-icon>
        导出 CSV
      </el-button>
      <el-button size="small" text @click="emit('clear')">取消选择</el-button>
      <span v-if="count > 500" class="text-rose text-xs">
        单次最多 500 条，请分批操作
      </span>
    </div>
  </transition>
</template>

<style scoped src="./RecordsBatchBar.css"></style>
