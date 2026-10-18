<script setup lang="ts">
/**
 * 字幕提取表单（API.md 13.7 POST /tools/subtitle）
 * 需要 ffmpeg + faster-whisper，缺失时后端返回 50001（api 层已提示）
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import { formatEta } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { Material, SubtitleFormat } from '@/types'
import type { SubtitlePayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '字幕提取' })

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'submitted', payload: ToolFormSubmit): void
}>()

const settingStore = useSettingStore()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const formRef = ref<FormInstance>()
const submitting = ref(false)
const materials = ref<Material[]>([])

const form = ref({
  material_ids: [] as number[],
  language: 'zh',
  model: 'base',
  format: 'srt' as SubtitleFormat,
  translate_to: '',
  output_dir: '',
})

const models = [
  { value: 'tiny', label: 'tiny（最快，精度最低）' },
  { value: 'base', label: 'base（默认，速度与精度均衡）' },
  { value: 'small', label: 'small（较准，耗时增加）' },
  { value: 'medium', label: 'medium（最准，最慢）' },
]
const languages = [
  { value: 'zh', label: 'zh 简体中文' },
  { value: 'en', label: 'en 英语' },
  { value: 'ja', label: 'ja 日语' },
  { value: 'ko', label: 'ko 韩语' },
  { value: 'auto', label: 'auto 自动识别' },
]
const formats: SubtitleFormat[] = ['srt', 'vtt', 'txt']

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 1)],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    materials.value = []
    form.value = {
      material_ids: [],
      language: 'zh',
      model: settingStore.settings['tools.subtitle_model'] || 'base',
      format: 'srt',
      translate_to: '',
      output_dir: settingStore.settings['tools.output_dir'] ?? '',
    }
    formRef.value?.clearValidate()
  },
)

function onMaterials(list: Material[]) {
  const one = list.slice(0, 1)
  materials.value = one
  form.value.material_ids = one.map((m) => m.id)
}

async function submit() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  if (submitting.value) return
  submitting.value = true
  try {
    const payload: SubtitlePayload = {
      material_id: form.value.material_ids[0],
      language: form.value.language,
      model: form.value.model,
      format: form.value.format,
      translate_to: form.value.translate_to.trim() || null,
      output_dir: form.value.output_dir.trim() || undefined,
    }
    const res = await toolApi.subtitle(payload, makeIdempotencyKey('subtitle'))
    const eta = res.estimated_seconds ? `，预计耗时 ${formatEta(res.estimated_seconds)}` : ''
    emit('submitted', {
      taskIds: [res.task_id],
      message: `已创建 1 个字幕提取任务（模型 ${res.model}）${eta}`,
    })
    visible.value = false
  } catch {
    /* 业务错误（含 50001 工具不可用）已由 api 层统一提示 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="640px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="视频 / 音频素材（单选）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="false"
          :max="1"
          :media-types="['video', 'audio']"
          title="选择待提取字幕的素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="识别语言">
          <el-select v-model="form.language" filterable allow-create style="width: 100%">
            <el-option v-for="l in languages" :key="l.value" :label="l.label" :value="l.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="识别模型">
          <el-select v-model="form.model" style="width: 100%">
            <el-option v-for="m in models" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="字幕格式">
          <el-select v-model="form.format" style="width: 100%">
            <el-option v-for="f in formats" :key="f" :label="f.toUpperCase()" :value="f" />
          </el-select>
        </el-form-item>

        <el-form-item label="翻译目标语言（留空不翻译）">
          <el-select
            v-model="form.translate_to"
            clearable
            filterable
            allow-create
            placeholder="不翻译"
            style="width: 100%"
          >
            <el-option v-for="l in languages.slice(0, 4)" :key="l.value" :label="l.label" :value="l.value" />
          </el-select>
        </el-form-item>
      </div>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <p class="form-tip text-xs text-muted">
        字幕提取依赖 ffmpeg 与语音识别后端（faster-whisper），模型越大越准但耗时越长；
        产出文件不入素材库，可在「下载记录」中查看任务产出路径。
      </p>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始提取</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 var(--sp-4);
}

.form-tip {
  margin: calc(-1 * var(--sp-2)) 0 0;
  line-height: 1.8;
}
</style>
