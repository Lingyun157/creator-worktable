<script setup lang="ts">
/**
 * 单条解析结果卡片（API.md 4.1）
 * 展示标题/作者/封面/时长/内容类型，并提供素材类型、清晰度与合集选集选择
 */
import { computed, ref } from 'vue'
import { formatBytes, formatDuration } from '@/utils/format'
import { PLATFORM_LABELS, type MediaType } from '@/types/common'
import {
  CONTENT_TYPE_LABELS,
  defaultQuality,
  isCollectionResult,
  mediaTypeChoices,
  qualityChoices,
} from './helpers'
import type { EntrySelection, ParseEntry } from './types'

const props = defineProps<{
  entry: ParseEntry
  /** 当前时间戳（ms），由父组件统一每秒推进，用于解析有效期倒计时 */
  nowMs: number
}>()

const emit = defineEmits<{
  'update:selection': [value: EntrySelection]
  remove: [id: string]
  retry: [url: string]
}>()

const result = computed(() => props.entry.result)
const selection = computed<EntrySelection>(() => props.entry.selection)
const items = computed(() => result.value?.items ?? [])

const coverFailed = ref(false)
const coverUrl = computed(() => (coverFailed.value ? '' : (result.value?.cover_url ?? '')))
const avatarUrl = computed(() => result.value?.author?.avatar_url ?? '')
const avatarInitial = computed(() => (result.value?.author?.name ?? '?').slice(0, 1))

const isCollection = computed(() => isCollectionResult(result.value))
const showEpisodes = computed(() => isCollection.value && items.value.length > 1)
const contentTypeLabel = computed(() =>
  result.value ? (CONTENT_TYPE_LABELS[result.value.content_type] ?? result.value.content_type) : '',
)
const platformLabel = computed(() =>
  result.value ? (PLATFORM_LABELS[result.value.platform] ?? result.value.platform) : '',
)

const mediaChoices = computed(() => mediaTypeChoices(result.value))
const qualityList = computed(() => qualityChoices(result.value, selection.value.mediaType))

/** 真实数据来源的可读名称（API.md 4.1 parse_source） */
const PARSE_SOURCE_LABELS: Record<string, string> = {
  'bilibili-api': 'B站 官方接口',
  'yt-dlp': 'yt-dlp',
  mock: '模拟数据',
}
const parseSourceLabel = computed(() => {
  const source = result.value?.parse_source
  if (!source) return ''
  return PARSE_SOURCE_LABELS[source] ?? source
})

/** 模拟模式说明：把服务端给出的真实降级原因透传给用户，并给出可操作建议 */
const mockDescription = computed(() => {
  const reason = result.value?.mock_reason
  const platform = result.value?.platform
  const advice =
    platform === 'douyin'
      ? '抖音已改为签名请求，需在「设置 → 下载」填写 download.cookie_douyin 后才能获取真实素材。'
      : '请检查网络是否可访问平台接口，或在「设置 → 外部工具」配置 yt-dlp 路径。'
  return reason
    ? `全部真实解析通道均失败，以下为结构化示例数据，仅用于界面联调，不会产生真实素材文件。\n失败原因：${reason}\n${advice}`
    : `真实解析通道均不可用，以下为结构化示例数据，仅用于界面联调，不会产生真实素材文件。${advice}`
})

/** 解析凭证剩余秒数；null 表示无有效期信息 */
const remaining = computed(() => {
  if (props.entry.expiresAt === null) return null
  return Math.max(0, Math.round((props.entry.expiresAt - props.nowMs) / 1000))
})
const expired = computed(() => remaining.value !== null && remaining.value <= 0)
const countdownText = computed(() => {
  if (remaining.value === null) return '有效期未返回'
  const total = remaining.value
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(Math.floor(total / 60))}:${pad(total % 60)}`
})

const selectedCount = computed(() => selection.value.indexes.length)
const firstN = ref(5)
const firstNOptions = computed(() => Math.min(Math.max(items.value.length, 1), 200))

function patch(next: Partial<EntrySelection>) {
  emit('update:selection', { ...selection.value, ...next })
}

/** el-radio-group 的载荷为宽泛联合类型，这里收敛回 MediaType */
function setMediaType(value: string | number | boolean | undefined) {
  const type: MediaType = value === 'audio' || value === 'image' ? value : 'video'
  patch({ mediaType: type, quality: defaultQuality(result.value, type, selection.value.quality) })
}

/** el-select 的载荷同上，非字符串时保持原值 */
function setQuality(value: unknown) {
  if (typeof value === 'string') patch({ quality: value as EntrySelection['quality'] })
}

function isChecked(index: number) {
  return selection.value.indexes.includes(index)
}

function toggleIndex(index: number) {
  const next = isChecked(index)
    ? selection.value.indexes.filter((i) => i !== index)
    : [...selection.value.indexes, index].sort((a, b) => a - b)
  patch({ indexes: next })
}

function selectAll() {
  patch({ indexes: items.value.map((item) => item.index) })
}

function invert() {
  patch({
    indexes: items.value.map((item) => item.index).filter((index) => !isChecked(index)),
  })
}

function selectFirstN() {
  const count = Math.min(Math.max(1, Number(firstN.value) || 1), items.value.length)
  patch({ indexes: items.value.slice(0, count).map((item) => item.index) })
}

function markCoverFailed() {
  coverFailed.value = true
}
</script>

<template>
  <article class="prc wt-card wt-card--hover" :class="{ 'is-expired': expired }">
    <div class="prc__head">
      <div class="prc__cover">
        <img v-if="coverUrl" :src="coverUrl" :alt="result?.title ?? '封面'" @error="markCoverFailed" />
        <span v-if="result?.duration" class="prc__cover-duration">
          {{ formatDuration(result.duration) }}
        </span>
      </div>

      <div class="prc__main">
        <div class="prc__title ellipsis" :title="result?.title">{{ result?.title || '未命名内容' }}</div>

        <div class="prc__meta">
          <el-avatar v-if="avatarUrl" :size="22" :src="avatarUrl" />
          <span v-else class="prc__avatar-fallback">{{ avatarInitial }}</span>
          <span class="prc__author ellipsis">{{ result?.author?.name || '未知作者' }}</span>
          <el-tag size="small" type="info" effect="plain">{{ contentTypeLabel }}</el-tag>
          <el-tag size="small" effect="plain">{{ platformLabel }}</el-tag>
          <span v-if="showEpisodes" class="prc__episodes-tag">共 {{ items.length }} 集</span>
        </div>

        <div class="prc__url ellipsis mono" :title="entry.url">{{ entry.url }}</div>

        <el-alert
          v-if="result?.is_mock"
          class="prc__mock"
          type="warning"
          :closable="false"
          title="模拟数据（未产生真实素材）"
          :description="mockDescription"
        />

        <div v-else-if="parseSourceLabel" class="prc__source">
          数据来源：{{ parseSourceLabel }}
        </div>
      </div>

      <el-button class="prc__remove" text size="small" title="移除该条" @click="emit('remove', entry.id)">
        移除
      </el-button>
    </div>

    <div class="prc__body">
      <div class="prc__controls">
        <div class="prc__field">
          <span class="prc__label">素材类型</span>
          <el-radio-group
            :model-value="selection.mediaType"
            size="small"
            @update:model-value="setMediaType($event)"
          >
            <el-radio-button v-for="choice in mediaChoices" :key="choice.code" :value="choice.code">
              {{ choice.label }}
            </el-radio-button>
          </el-radio-group>
        </div>

        <div class="prc__field">
          <span class="prc__label">清晰度</span>
          <el-select
            :model-value="selection.quality"
            size="small"
            class="prc__quality"
            placeholder="选择清晰度"
            @update:model-value="setQuality($event)"
          >
            <el-option
              v-for="choice in qualityList"
              :key="choice.code"
              :label="choice.label"
              :value="choice.code"
              :disabled="choice.disabled"
            >
              <span class="prc__option">
                <span class="ellipsis">{{ choice.label }}</span>
                <span v-if="choice.disabled" class="prc__option-note">{{ choice.hint }}</span>
                <span v-else-if="choice.size" class="prc__option-note mono">
                  {{ formatBytes(choice.size) }}
                </span>
              </span>
            </el-option>
          </el-select>
        </div>
      </div>

      <div v-if="showEpisodes" class="prc__episodes">
        <div class="prc__episodes-head">
          <span class="prc__episodes-title">
            选集下载
            <span class="text-muted">已选 {{ selectedCount }} / {{ items.length }} 集</span>
          </span>
          <div class="prc__episodes-actions">
            <el-button size="small" text :disabled="expired" @click="selectAll">全选</el-button>
            <el-button size="small" text :disabled="expired" @click="invert">反选</el-button>
            <el-input-number
              v-model="firstN"
              size="small"
              :min="1"
              :max="firstNOptions"
              controls-position="right"
              class="prc__first-n"
            />
            <el-button size="small" :disabled="expired" @click="selectFirstN">只选前 N 集</el-button>
          </div>
        </div>

        <ul class="prc__episode-list wt-scroll">
          <li
            v-for="item in items"
            :key="item.item_id || item.index"
            class="prc__episode"
            :class="{ 'is-checked': isChecked(item.index) }"
            @click="toggleIndex(item.index)"
          >
            <span class="prc__episode-check" @click.stop>
              <el-checkbox
                :model-value="isChecked(item.index)"
                :disabled="expired"
                @update:model-value="toggleIndex(item.index)"
              />
            </span>
            <span class="prc__episode-index">{{ item.index }}</span>
            <span class="prc__episode-cover">
              <img v-if="item.cover_url" :src="item.cover_url" :alt="item.title" loading="lazy" />
            </span>
            <span class="prc__episode-title ellipsis" :title="item.title">{{ item.title }}</span>
            <span class="prc__episode-duration mono">{{ formatDuration(item.duration) }}</span>
          </li>
        </ul>
      </div>
    </div>

    <div class="prc__foot">
      <span v-if="expired" class="prc__expired">
        解析已过期，请重新解析
        <el-button link type="primary" size="small" @click="emit('retry', entry.url)">
          重新解析
        </el-button>
      </span>
      <span v-else class="prc__ttl text-muted">
        解析结果有效期 {{ countdownText }}
      </span>
      <span v-if="selection.mediaType === 'audio'" class="prc__hint text-muted">音频模式将以 audio_only 提交</span>
    </div>
  </article>
</template>

<style scoped src="./ParseResultCard.css"></style>
