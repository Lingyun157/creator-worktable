<script setup lang="ts">
/**
 * 下载记录状态单元格：状态标签 + 模拟标签 + 失败原因 tooltip
 * （错误码 / 错误信息来自 API.md 7.1 DownloadRecord）
 */
import { TASK_STATUS_LABELS, TASK_STATUS_TAG, type DownloadRecord, type TaskStatus } from '@/types'

defineProps<{
  /** 当前行记录 */
  row: DownloadRecord
}>()

function statusLabel(s: TaskStatus): string {
  return TASK_STATUS_LABELS[s] ?? s
}

function statusTag(s: TaskStatus) {
  return TASK_STATUS_TAG[s] ?? 'info'
}
</script>

<template>
  <div class="cell-status">
    <el-tag :type="statusTag(row.status)" size="small" effect="light">
      {{ statusLabel(row.status) }}
    </el-tag>
    <el-tag v-if="row.is_mock" size="small" type="warning" effect="plain">模拟</el-tag>
    <el-tooltip
      v-if="row.status === 'failed' && (row.error_message || row.error_code)"
      placement="top"
    >
      <template #content>
        <div class="err-tip">
          <div v-if="row.error_code" class="mono">错误码 {{ row.error_code }}</div>
          <div>{{ row.error_message || '未提供失败原因' }}</div>
        </div>
      </template>
      <span class="cell-status__error">失败原因</span>
    </el-tooltip>
  </div>
</template>

<style scoped src="./RecordsStatusCell.css"></style>
