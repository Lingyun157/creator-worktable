<script setup lang="ts">
/**
 * 工具表单弹窗调度器：按 ToolInfo.key 渲染对应的表单弹窗
 *
 * 各表单自身是一个独立 el-dialog（props: modelValue / title，
 * emits: update:modelValue / submitted），此处只做路由与事件透传。
 */
import { computed, type Component } from 'vue'
import type { ToolInfo } from '@/types/tool'
import type { ToolFormSubmit } from './types'
import ConvertForm from './ConvertForm.vue'
import TrimForm from './TrimForm.vue'
import ExtractAudioForm from './ExtractAudioForm.vue'
import CompressForm from './CompressForm.vue'
import DurationForm from './DurationForm.vue'
import SubtitleForm from './SubtitleForm.vue'
import CropCoverForm from './CropCoverForm.vue'
import UpscaleForm from './UpscaleForm.vue'
import InterpolateForm from './InterpolateForm.vue'
import AnimeDenoiseForm from './AnimeDenoiseForm.vue'

const props = defineProps<{
  modelValue: boolean
  /** 当前打开的工具卡片，为 null 时不渲染任何表单 */
  tool: ToolInfo | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'submitted', payload: ToolFormSubmit): void
}>()

/** 工具 key → 表单组件 */
const FORM_MAP: Record<string, Component> = {
  convert: ConvertForm,
  trim: TrimForm,
  extract_audio: ExtractAudioForm,
  compress: CompressForm,
  duration: DurationForm,
  subtitle: SubtitleForm,
  crop_cover: CropCoverForm,
  upscale: UpscaleForm,
  interpolate: InterpolateForm,
  anime_denoise: AnimeDenoiseForm,
}

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const formComponent = computed<Component | null>(() => {
  if (!props.tool) return null
  return FORM_MAP[props.tool.key] ?? null
})
</script>

<template>
  <component
    :is="formComponent"
    v-if="formComponent"
    v-model="visible"
    :title="tool?.name ?? '创作工具'"
    @submitted="(payload: ToolFormSubmit) => emit('submitted', payload)"
  />
</template>
