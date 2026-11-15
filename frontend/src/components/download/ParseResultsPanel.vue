<script setup lang="ts">
/**
 * 解析结果区：加载骨架 / 整体失败错误态 / 逐条结果列表 / 空状态
 */
import EmptyState from '@/components/EmptyState.vue'
import DownloadBatchList from './DownloadBatchList.vue'
import type { EntrySelection, ParseEntry } from './types'

defineProps<{
  parsing: boolean
  entries: ParseEntry[]
  parseFailed: boolean
  parseErrorMessage: string
  nowMs: number
}>()

const emit = defineEmits<{
  parse: []
  'update:selection': [id: string, value: EntrySelection]
  remove: [id: string]
  retry: [url: string]
}>()
</script>

<template>
  <section class="prp">
    <div v-if="parsing && entries.length === 0" class="wt-card">
      <div class="wt-card__body">
        <el-skeleton :rows="5" animated />
        <p class="wt-loading-text">正在解析…</p>
      </div>
    </div>

    <EmptyState
      v-else-if="parseFailed"
      title="解析请求失败"
      :description="parseErrorMessage || '无法连接解析服务，请确认后端已启动后重试'"
      error
    >
      <el-button type="primary" :loading="parsing" @click="emit('parse')">重试解析</el-button>
    </EmptyState>

    <DownloadBatchList
      v-else-if="entries.length"
      :entries="entries"
      :now-ms="nowMs"
      @update:selection="(id, value) => emit('update:selection', id, value)"
      @remove="emit('remove', $event)"
      @retry="emit('retry', $event)"
    />

    <EmptyState
      v-else
      title="还没有解析结果"
      description="粘贴链接后点击「开始解析」，解析成功即可选择清晰度、素材类型与合集剧集并一键下载入库。"
    />
  </section>
</template>

<style scoped>
.prp {
  display: flex;
  flex-direction: column;
  gap: var(--sp-5);
}
</style>
