<script setup lang="ts">
/**
 * 下载记录行操作：重试 / 打开文件夹 / 重新入库 / 删除
 *
 * 具体逻辑由 useRecordActions.ts 提供，这里只负责渲染与向上派发事件。
 */
import type { DownloadRecord } from '@/types'

defineProps<{
  /** 当前行记录 */
  row: DownloadRecord
  /** 正在执行操作的记录 id（按钮 loading / 禁用依据） */
  busyId: number | null
}>()

const emit = defineEmits<{
  (e: 'retry', row: DownloadRecord): void
  (e: 'open-folder', row: DownloadRecord): void
  (e: 'add-to-library', row: DownloadRecord): void
  (e: 'remove', row: DownloadRecord): void
}>()
</script>

<template>
  <div class="row-actions">
    <el-button
      size="small"
      text
      type="primary"
      :loading="busyId === row.id"
      @click="emit('retry', row)"
    >
      重试
    </el-button>
    <el-button
      size="small"
      text
      :disabled="!row.file_path || busyId === row.id"
      @click="emit('open-folder', row)"
    >
      打开文件夹
    </el-button>
    <el-button
      size="small"
      text
      :disabled="!!row.material_id || busyId === row.id"
      @click="emit('add-to-library', row)"
    >
      {{ row.material_id ? '已入库' : '重新入库' }}
    </el-button>
    <el-button
      size="small"
      text
      type="danger"
      :disabled="busyId === row.id"
      @click="emit('remove', row)"
    >
      删除
    </el-button>
  </div>
</template>

<style scoped src="./RecordsRowActions.css"></style>
