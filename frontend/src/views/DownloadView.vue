<script setup lang="ts">
/**
 * 视频下载页（API.md 第六章解析 / 第七章下载 / 第十七章实时进度）
 *
 * 链接解析 → 逐条确认清晰度与选集 → 入库设置 → 一键下载 → 订阅实时进度
 * 逻辑拆在 components/download 下：useParseQueue / useDownloadSubmit / 各面板组件
 */
import { computed, onMounted, onUnmounted, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useLibraryStore, useSettingStore } from '@/stores'
import PageHeader from '@/components/PageHeader.vue'
import LinkInputPanel from '@/components/download/LinkInputPanel.vue'
import ParseResultsPanel from '@/components/download/ParseResultsPanel.vue'
import DownloadSettingsPanel from '@/components/download/DownloadSettingsPanel.vue'
import SubmittedTasksPanel from '@/components/download/SubmittedTasksPanel.vue'
import { useParseQueue } from '@/components/download/useParseQueue'
import { useDownloadSubmit } from '@/components/download/useDownloadSubmit'
import { collectionOf, isExpired } from '@/components/download/helpers'
import type { DownloadFormState } from '@/components/download/types'
import { extractUrls } from '@/utils'
import { QUALITY_LABELS, type MediaType, type QualityCode } from '@/types/common'

/** POST /parse/batch 单次上限（API.md 6.3） */
const MAX_BATCH = 50

const libraryStore = useLibraryStore()
const settingStore = useSettingStore()

/* ---------------- 链接输入 ---------------- */
const rawText = ref('')
const urls = computed(() => extractUrls(rawText.value))
const targetUrls = computed(() => urls.value.slice(0, MAX_BATCH))
const overflowCount = computed(() => Math.max(0, urls.value.length - MAX_BATCH))

/* ---------------- 入库设置（全局一次） ---------------- */
const form = reactive<DownloadFormState>({
  mediaType: 'video',
  quality: 'original',
  categoryId: null,
  tags: [],
  namingTemplate: '{title}-{author}-{quality}',
  autoAddToLibrary: true,
})

const { entries, parsing, parseFailed, parseErrorMessage, runParse, parseOne, setSelection, removeEntry, clearAll, applyDefaults } =
  useParseQueue(() => form)
const { submitting, submitError, submittedTasks, submit, goRecords } = useDownloadSubmit(() => form)

/* ---------------- 解析有效期倒计时 ---------------- */
const nowMs = ref(Date.now())
let tickTimer: ReturnType<typeof setInterval> | null = null

const readyEntries = computed(() =>
  entries.value.filter((entry) => entry.status === 'success' && !isExpired(entry, nowMs.value)),
)
const expiredCount = computed(
  () => entries.value.filter((entry) => entry.status === 'success' && isExpired(entry, nowMs.value)).length,
)
const emptyCollectionCount = computed(
  () =>
    readyEntries.value.filter(
      (entry) => collectionOf(entry) !== null && entry.selection.indexes.length === 0,
    ).length,
)
/** 有过期结果或合集未选集时不可提交，按钮置灰 */
const canSubmit = computed(
  () =>
    readyEntries.value.length > 0 &&
    expiredCount.value === 0 &&
    emptyCollectionCount.value === 0 &&
    !submitting.value,
)

function startParse() {
  void runParse(targetUrls.value, overflowCount.value, MAX_BATCH)
}

function startOne(url: string) {
  void parseOne(url)
}

function handleClear() {
  rawText.value = ''
  clearAll()
}

/** 单条提交走 /downloads，多条走 /downloads/batch（两者均支持命名模板与合集选集） */
function handleSubmit() {
  if (emptyCollectionCount.value > 0) {
    ElMessage.warning('有合集未选择任何剧集，请先勾选要下载的集数')
    return
  }
  if (expiredCount.value > 0) {
    ElMessage.warning('有解析结果已过期，请重新解析或移除后再下载')
    return
  }
  void submit(readyEntries.value)
}

/* ---------------- 设置初始化与联动 ---------------- */
function asMediaType(value: string): MediaType {
  return value === 'audio' || value === 'image' ? value : 'video'
}

function asQuality(value: string): QualityCode {
  return value in QUALITY_LABELS ? (value as QualityCode) : 'original'
}

async function initSettings() {
  try {
    await settingStore.loadSettings()
  } catch {
    /* store 内部已用默认值兜底 */
  }
  form.mediaType = asMediaType(settingStore.settings['download.default_media_type'])
  form.quality = asQuality(settingStore.settings['download.default_quality'])
  form.namingTemplate =
    settingStore.settings['download.naming_template'] || '{title}-{author}-{quality}'
  form.autoAddToLibrary = settingStore.settings['download.auto_add_to_library'] !== false
  void libraryStore.loadCategories(true)
}

/** 素材类型 / 清晰度变更时同步到所有待下载项 */
watch(
  () => [form.mediaType, form.quality],
  () => applyDefaults(form.mediaType, form.quality),
)

onMounted(() => {
  tickTimer = setInterval(() => {
    nowMs.value = Date.now()
  }, 1000)
  void initSettings()
})

onUnmounted(() => {
  if (tickTimer) clearInterval(tickTimer)
  tickTimer = null
})
</script>

<template>
  <div class="dl">
    <PageHeader
      eyebrow="02 — ACQUIRE"
      title="把链接变成素材"
      description="粘贴 B站 / 抖音 链接，解析后确认清晰度与选集，一键下载并自动入库。"
    >
      <template #actions>
        <el-button @click="goRecords">
          下载记录
        </el-button>
        <el-button type="primary" :disabled="!canSubmit" :loading="submitting" @click="handleSubmit">
          一键下载{{ readyEntries.length ? `（${readyEntries.length} 条）` : '' }}
        </el-button>
      </template>
    </PageHeader>

    <div class="dl__grid">
      <div class="dl__main">
        <LinkInputPanel
          v-model="rawText"
          class="wt-reveal"
          v-reveal
          :urls-count="urls.length"
          :overflow-count="overflowCount"
          :max-batch="MAX_BATCH"
          :parsing="parsing"
          @parse="startParse"
          @clear="handleClear"
        />

        <ParseResultsPanel
          class="wt-reveal wt-reveal--soft"
          v-reveal
          :parsing="parsing"
          :entries="entries"
          :parse-failed="parseFailed"
          :parse-error-message="parseErrorMessage"
          :now-ms="nowMs"
          @parse="startParse"
          @update:selection="setSelection"
          @remove="removeEntry"
          @retry="startOne"
        />
      </div>

      <aside class="dl__aside wt-reveal wt-reveal--right" v-reveal>
        <DownloadSettingsPanel
          :form="form"
          :entries="entries"
          :category-options="libraryStore.categoryOptions"
          :ready-count="readyEntries.length"
          :expired-count="expiredCount"
          :can-submit="canSubmit"
          :submitting="submitting"
          :submit-error="submitError"
          @submit="handleSubmit"
        />
      </aside>
    </div>

    <SubmittedTasksPanel
      :tasks="submittedTasks"
      class="wt-reveal wt-reveal--soft"
      v-reveal
      @open-records="goRecords"
    />
  </div>
</template>

<style scoped>
.dl {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
}

.dl__grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 360px;
  gap: var(--sp-6);
  align-items: start;
}

.dl__main {
  display: flex;
  flex-direction: column;
  gap: var(--sp-6);
  min-width: 0;
}

.dl__aside {
  position: sticky;
  top: calc(var(--dock-inset) + var(--dock-height) + var(--sp-4));
}

@media (max-width: 1180px) {
  .dl__grid {
    grid-template-columns: minmax(0, 1fr);
  }
  .dl__aside {
    position: static;
  }
}
</style>
