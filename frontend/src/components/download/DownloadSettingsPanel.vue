<script setup lang="ts">
/**
 * 入库设置区：全局一次设置，应用到所有待下载项
 * 表单对象由父组件持有（props.form 为响应式对象，直接改写其字段即生效）
 */
import { computed } from 'vue'
import TagSelect from '@/components/TagSelect.vue'
import NamingTemplateInput from '@/components/NamingTemplateInput.vue'
import { defaultQuality, qualityChoices, type QualityChoice } from './helpers'
import { MEDIA_TYPE_LABELS, QUALITY_LABELS, type MediaType, type QualityCode } from '@/types/common'
import type { DownloadFormState, ParseEntry } from './types'

const props = defineProps<{
  form: DownloadFormState
  /** 当前解析结果，用于推导全局可选清晰度 */
  entries: ParseEntry[]
  categoryOptions: Array<{ value: number; label: string }>
  readyCount: number
  expiredCount: number
  canSubmit: boolean
  submitting: boolean
  submitError: string
}>()

const emit = defineEmits<{
  submit: []
}>()

const mediaTypeOptions = (Object.keys(MEDIA_TYPE_LABELS) as MediaType[]).map((code) => ({
  code,
  label: MEDIA_TYPE_LABELS[code],
}))

/** 全局清晰度选项：所有解析结果的并集，为空时回退全量枚举 */
const qualityOptions = computed<QualityChoice[]>(() => {
  const map = new Map<QualityCode, QualityChoice>()
  for (const entry of props.entries) {
    if (entry.status !== 'success') continue
    for (const choice of qualityChoices(entry.result, props.form.mediaType)) {
      if (!map.has(choice.code)) map.set(choice.code, choice)
    }
  }
  return map.size > 0 ? Array.from(map.values()) : qualityChoices(null, props.form.mediaType)
})

/** 切换素材类型时把清晰度收敛到可用档位（音频 → audio_only） */
function setMediaType(value: string | number | boolean | undefined) {
  const type: MediaType = value === 'audio' || value === 'image' ? value : 'video'
  props.form.mediaType = type
  props.form.quality = defaultQuality(null, type, props.form.quality)
}

function setQuality(value: unknown) {
  if (typeof value !== 'string' || !(value in QUALITY_LABELS)) return
  props.form.quality = value as QualityCode
}
</script>

<template>
  <section class="wt-card dsp">
    <header class="wt-card__header">
      <div class="wt-card__title">
        入库设置
      </div>
      <el-tag size="small" type="info" effect="plain">应用于全部待下载项</el-tag>
    </header>

    <div class="wt-card__body dsp__form">
      <div class="dsp__item">
        <label class="dsp__label">素材类型</label>
        <el-radio-group
          :model-value="form.mediaType"
          size="small"
          @update:model-value="setMediaType($event)"
        >
          <el-radio-button v-for="option in mediaTypeOptions" :key="option.code" :value="option.code">
            {{ option.label }}
          </el-radio-button>
        </el-radio-group>
      </div>

      <div class="dsp__item">
        <label class="dsp__label">清晰度</label>
        <el-select
          :model-value="form.quality"
          size="small"
          class="w-full"
          placeholder="选择清晰度"
          @update:model-value="setQuality($event)"
        >
          <el-option
            v-for="choice in qualityOptions"
            :key="choice.code"
            :label="choice.label"
            :value="choice.code"
            :disabled="choice.disabled"
          />
        </el-select>
        <p class="dsp__hint">档位来自解析结果，原画质等同平台最高可用</p>
      </div>

      <div class="dsp__item">
        <label class="dsp__label">目标分类</label>
        <el-select
          v-model="form.categoryId"
          size="small"
          class="w-full"
          clearable
          placeholder="留空则按平台自动归档"
        >
          <el-option
            v-for="option in categoryOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </el-select>
      </div>

      <div class="dsp__item">
        <label class="dsp__label">标签</label>
        <TagSelect v-model="form.tags" size="small" placeholder="选择或输入标签（自动创建）" />
      </div>

      <div class="dsp__item">
        <label class="dsp__label">命名模板</label>
        <NamingTemplateInput v-model="form.namingTemplate" />
      </div>

      <el-switch v-model="form.autoAddToLibrary" active-text="下载完成后自动入库" />

      <el-alert v-if="submitError" type="error" :closable="false" :title="submitError" />
      <el-alert
        v-if="expiredCount > 0"
        type="warning"
        :closable="false"
        :title="`有 ${expiredCount} 条解析已过期，请重新解析或移除后再下载`"
      />

      <el-button type="primary" class="w-full" :disabled="!canSubmit" :loading="submitting" @click="emit('submit')">
        一键下载{{ readyCount ? `（${readyCount} 条）` : '' }}
      </el-button>
    </div>
  </section>
</template>

<style scoped>
.dsp {
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-md);
}

.dsp__form {
  display: flex;
  flex-direction: column;
  gap: var(--sp-4);
}

.dsp__item {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.dsp__label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
}

.dsp__hint {
  font-size: 11.5px;
  color: var(--text-muted);
}
</style>
