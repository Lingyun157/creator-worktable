<script setup lang="ts">
/**
 * 素材在线预览弹窗：视频 / 音频走 GET /materials/{id}/stream（HTTP Range），图片直接展示
 */
import { computed, ref, watch } from 'vue'
import { materialApi } from '@/api'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { Material } from '@/types'
import {
  formatBytes,
  formatDateTime,
  formatDuration,
  formatResolution,
} from '@/utils/format'

const props = defineProps<{
  modelValue: boolean
  material: Material | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'edit', material: Material): void
}>()

const mediaError = ref(false)

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const streamUrl = computed(() =>
  props.material ? materialApi.streamUrl(props.material.id, false) : '',
)

const isImage = computed(() => props.material?.media_type === 'image')

const title = computed(() => props.material?.title ?? '素材预览')

const metaRows = computed(() => {
  const m = props.material
  if (!m) return []
  return [
    { label: '类型', value: MEDIA_TYPE_LABELS[m.media_type] ?? m.media_type },
    { label: '平台', value: PLATFORM_LABELS[m.platform] ?? m.platform },
    { label: '作者', value: m.author || '—' },
    { label: '清晰度', value: m.quality ?? '—' },
    { label: '时长', value: formatDuration(m.duration) },
    { label: '分辨率', value: formatResolution(m.width, m.height) },
    { label: '体积', value: formatBytes(m.file_size) },
    { label: '入库时间', value: formatDateTime(m.created_at) },
    { label: '所属分类', value: m.category_name || '未分类' },
    { label: '格式', value: m.ext },
  ]
})

// 切换素材时重置错误态
watch(
  () => props.material?.id,
  () => {
    mediaError.value = false
  },
)
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="880px" align-center destroy-on-close top="6vh">
    <div v-if="material" class="preview">
      <div class="preview__stage">
        <img
          v-if="isImage"
          :src="streamUrl"
          :alt="material.title"
          class="preview__image"
          @error="mediaError = true"
        />
        <video
          v-else-if="material.media_type === 'video'"
          :src="streamUrl"
          class="preview__media"
          controls
          autoplay
          preload="metadata"
          @error="mediaError = true"
        />
        <audio
          v-else
          :src="streamUrl"
          class="preview__audio"
          controls
          autoplay
          preload="metadata"
          @error="mediaError = true"
        />

        <div v-if="mediaError" class="preview__error">
          <el-icon><WarningFilled /></el-icon>
          <p>无法加载预览流，素材文件可能已丢失或被移动</p>
          <span class="mono text-xs">{{ material.file_path }}</span>
        </div>
      </div>

      <div class="preview__meta">
        <el-descriptions :column="2" size="small" border>
          <el-descriptions-item v-for="row in metaRows" :key="row.label" :label="row.label">
            <span class="ellipsis" :title="String(row.value)">{{ row.value }}</span>
          </el-descriptions-item>
        </el-descriptions>

        <div class="preview__path">
          <span class="text-xs text-muted">文件路径</span>
          <code class="mono">{{ material.file_path }}</code>
        </div>

        <div v-if="material.tags?.length" class="preview__tags">
          <el-tag
            v-for="tag in material.tags"
            :key="tag.id"
            size="small"
            effect="light"
            :style="{ '--el-tag-bg-color': `${tag.color}1a`, '--el-tag-text-color': tag.color, '--el-tag-border-color': `${tag.color}33` }"
          >
            {{ tag.name }}
          </el-tag>
        </div>

        <div v-if="material.notes" class="preview__notes">
          <span class="text-xs text-muted">备注</span>
          <p>{{ material.notes }}</p>
        </div>
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
      <el-button v-if="material" type="primary" @click="emit('edit', material)">
        <el-icon><EditPen /></el-icon>编辑信息
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.preview {
  display: flex;
  flex-direction: column;
  gap: var(--sp-5);
}

.preview__stage {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 300px;
  max-height: 56vh;
  border-radius: var(--r-lg);
  background: #0b0e1a;
  overflow: hidden;
}

.preview__media,
.preview__image {
  max-width: 100%;
  max-height: 56vh;
  object-fit: contain;
  display: block;
}

.preview__audio {
  width: 82%;
}

.preview__error {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--sp-2);
  padding: var(--sp-8);
  color: rgba(255, 255, 255, 0.72);
  text-align: center;
}
.preview__error .el-icon {
  font-size: 30px;
  color: var(--accent-amber);
}
.preview__error p {
  font-size: 13.5px;
}
.preview__error span {
  max-width: 100%;
  word-break: break-all;
  opacity: 0.6;
}

.preview__meta {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.preview__path {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.preview__path code {
  padding: 8px 12px;
  border-radius: var(--r-sm);
  background: var(--bg-sunken);
  color: var(--text-secondary);
  word-break: break-all;
  font-size: 12px;
}

.preview__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preview__notes {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.preview__notes p {
  padding: 10px 12px;
  border-radius: var(--r-sm);
  background: var(--bg-surface-2);
  border: 1px solid var(--border-light);
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-secondary);
  white-space: pre-wrap;
}
</style>
