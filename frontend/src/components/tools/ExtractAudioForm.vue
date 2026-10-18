<script setup lang="ts">
/**
 * 音视频分离表单（API.md 13.4 POST /tools/extract-audio）
 * 批量提取视频音轨（1~50 条视频素材）
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { Material } from '@/types'
import type { ExtractAudioPayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '音视频分离' })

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
  format: 'mp3',
  bitrate: '192k',
  sample_rate: 44100,
  channels: 2,
  output_dir: '',
  add_to_library: true,
})

const formats = ['mp3', 'wav', 'aac', 'm4a', 'flac']
const bitrates = ['128k', '192k', '320k']
const sampleRates = [22050, 44100, 48000]

/** 无损格式无需码率 */
const lossless = computed(() => ['wav', 'flac'].includes(form.value.format))

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 50)],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    materials.value = []
    form.value = {
      material_ids: [],
      format: 'mp3',
      bitrate: '192k',
      sample_rate: 44100,
      channels: 2,
      output_dir: settingStore.settings['tools.output_dir'] ?? '',
      add_to_library: true,
    }
    formRef.value?.clearValidate()
  },
)

function onMaterials(list: Material[]) {
  materials.value = list
  form.value.material_ids = list.map((m) => m.id)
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
    const payload: ExtractAudioPayload = {
      material_ids: form.value.material_ids,
      format: form.value.format,
      bitrate: lossless.value ? undefined : form.value.bitrate,
      sample_rate: form.value.sample_rate,
      channels: form.value.channels,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.extractAudio(payload, makeIdempotencyKey('extract-audio'))
    const total = res.total ?? res.task_ids?.length ?? 0
    emit('submitted', { taskIds: res.task_ids ?? [], message: `已创建 ${total} 个音频分离任务` })
    visible.value = false
  } catch {
    /* 业务错误已由 api 层统一提示 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="640px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="视频素材（1~50 条）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="50"
          :media-types="['video']"
          title="选择视频素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="音频格式">
          <el-select v-model="form.format" style="width: 100%">
            <el-option v-for="f in formats" :key="f" :label="f.toUpperCase()" :value="f" />
          </el-select>
        </el-form-item>

        <el-form-item label="码率（有损格式生效）">
          <el-select v-model="form.bitrate" :disabled="lossless" style="width: 100%">
            <el-option v-for="b in bitrates" :key="b" :label="b" :value="b" />
          </el-select>
        </el-form-item>

        <el-form-item label="采样率">
          <el-select v-model="form.sample_rate" style="width: 100%">
            <el-option v-for="s in sampleRates" :key="s" :label="`${s} Hz`" :value="s" />
          </el-select>
        </el-form-item>

        <el-form-item label="声道">
          <el-radio-group v-model="form.channels">
            <el-radio-button :value="1">单声道</el-radio-button>
            <el-radio-button :value="2">立体声</el-radio-button>
          </el-radio-group>
        </el-form-item>
      </div>

      <p v-if="lossless" class="form-tip text-xs text-muted">
        {{ form.format.toUpperCase() }} 为无损格式，码率设置不生效。
      </p>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「音频素材」">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始分离</el-button>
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
  margin: calc(-1 * var(--sp-2)) 0 var(--sp-3);
}
</style>
