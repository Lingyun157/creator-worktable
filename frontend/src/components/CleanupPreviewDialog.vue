<script setup lang="ts">
/**
 * 查重「清理预演」弹窗：展示 dry_run 结果，确认后才真正执行删除
 * （从 DuplicatePanel 拆出，保持单文件可读性）
 */
import { computed } from 'vue'
import { formatBytes } from '@/utils/format'
import type { DedupCleanResult } from '@/types'

const props = defineProps<{
  modelValue: boolean
  preview: DedupCleanResult | null
  cleaning?: boolean
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'confirm'): void
  (e: 'repreview'): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})
</script>

<template>
  <el-dialog v-model="visible" title="清理预演（未执行）" width="600px" align-center>
    <el-alert
      type="warning"
      show-icon
      :closable="false"
      title="以下为预演结果，尚未删除任何文件"
      description="确认无误后点击「确认执行清理」才会真正删除重复文件。"
      class="mb-4"
    />

    <div class="preview-summary">
      <div class="preview-summary__item">
        <span class="text-muted text-xs">重复分组</span>
        <strong>{{ preview?.group_count ?? 0 }}</strong>
      </div>
      <div class="preview-summary__item">
        <span class="text-muted text-xs">将移除文件</span>
        <strong class="text-rose">{{ preview?.will_remove ?? 0 }}</strong>
      </div>
      <div class="preview-summary__item">
        <span class="text-muted text-xs">预计释放</span>
        <strong class="text-emerald">{{ formatBytes(preview?.will_free_bytes ?? 0) }}</strong>
      </div>
    </div>

    <el-table :data="preview?.items ?? []" size="small" class="wt-table mt-4" max-height="240">
      <el-table-column prop="keep_id" label="保留素材 ID" width="120" />
      <el-table-column label="移除素材 ID">
        <template #default="{ row }">
          <span class="mono text-xs">{{ row.remove_ids.join(', ') }}</span>
        </template>
      </el-table-column>
      <el-table-column label="释放空间" width="110" align="right">
        <template #default="{ row }">{{ formatBytes(row.freed_bytes) }}</template>
      </el-table-column>
    </el-table>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button @click="emit('repreview')">重新预演</el-button>
      <el-button type="danger" :loading="cleaning" @click="emit('confirm')">
        确认执行清理
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped src="./CleanupPreviewDialog.css"></style>
