<script setup lang="ts">
/**
 * 批量解析结果列表：逐条展示成功卡片与失败行
 * POST /parse/batch 在 api 层为 silent，这里必须把每条的 error.message 渲染出来
 */
import { computed } from 'vue'
import ParseResultCard from './ParseResultCard.vue'
import type { EntrySelection, ParseEntry } from './types'

const props = defineProps<{
  entries: ParseEntry[]
  /** 当前时间戳（ms），统一由页面每秒推进 */
  nowMs: number
}>()

const emit = defineEmits<{
  'update:selection': [id: string, value: EntrySelection]
  remove: [id: string]
  retry: [url: string]
}>()

const successCount = computed(() => props.entries.filter((e) => e.status === 'success').length)
const failedCount = computed(() => props.entries.filter((e) => e.status === 'failed').length)
</script>

<template>
  <div class="dbl">
    <div v-if="entries.length > 1" class="dbl__summary">
      <span class="dbl__summary-item">共 {{ entries.length }} 条链接</span>
      <span class="dbl__summary-item is-ok">成功 {{ successCount }} 条</span>
      <span class="dbl__summary-item" :class="{ 'is-bad': failedCount > 0 }">失败 {{ failedCount }} 条</span>
    </div>

    <div class="dbl__list">
      <template v-for="entry in entries" :key="entry.id">
        <!-- 解析中 -->
        <div v-if="entry.status === 'parsing'" class="dbl__loading wt-card">
          <el-skeleton :rows="2" animated />
        </div>

        <!-- 单条失败：明确展示 error.message -->
        <div v-else-if="entry.status === 'failed'" class="dbl__error wt-card">
          <div class="dbl__error-main">
            <div class="dbl__error-url ellipsis mono" :title="entry.url">{{ entry.url }}</div>
            <div class="dbl__error-msg">
              <el-tag v-if="entry.errorCode !== null" size="small" type="danger" effect="plain">
                {{ entry.errorCode }}
              </el-tag>
              <span>{{ entry.errorMessage || '解析失败，请稍后重试' }}</span>
            </div>
          </div>
          <div class="dbl__error-actions">
            <el-button size="small" @click="emit('retry', entry.url)">重新解析</el-button>
            <el-button size="small" text @click="emit('remove', entry.id)">移除</el-button>
          </div>
        </div>

        <!-- 解析成功 -->
        <ParseResultCard
          v-else
          :entry="entry"
          :now-ms="nowMs"
          @update:selection="(value) => emit('update:selection', entry.id, value)"
          @remove="emit('remove', entry.id)"
          @retry="emit('retry', entry.url)"
        />
      </template>
    </div>
  </div>
</template>

<style scoped>
.dbl__summary {
  display: flex;
  align-items: center;
  gap: var(--sp-4);
  margin-bottom: var(--sp-3);
  font-size: 12.5px;
  color: var(--text-secondary);
}

.dbl__summary-item.is-ok {
  color: var(--accent-emerald);
}

.dbl__summary-item.is-bad {
  color: var(--accent-rose);
}

.dbl__list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.dbl__loading {
  padding: var(--sp-4) var(--sp-5);
}

.dbl__error {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  padding: var(--sp-3) var(--sp-5);
  border-color: var(--accent-rose);
  background: var(--bg-surface);
}

.dbl__error-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 34px;
  height: 34px;
  border-radius: var(--r-md);
  background: rgba(244, 63, 94, 0.1);
  color: var(--accent-rose);
  font-size: 17px;
}

.dbl__error-main {
  flex: 1;
  min-width: 0;
}

.dbl__error-url {
  font-size: 12px;
  color: var(--text-muted);
}

.dbl__error-msg {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: 4px;
  font-size: 13px;
  color: var(--accent-rose);
}

.dbl__error-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-1);
  flex-shrink: 0;
}
</style>
