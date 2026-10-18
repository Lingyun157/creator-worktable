<script setup lang="ts">
/**
 * 画质压缩表单（API.md 13.5 POST /tools/compress）
 * 适配平台上传规格：按质量（crf）或按目标体积（target_size，两遍编码）
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import { formatBytes } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { CompressMode, Material } from '@/types'
import type { CompressPayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '画质压缩' })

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
  mode: 'crf' as CompressMode,
  crf: 26,
  target_size_mb: null as number | null,
  resolution: '',
  preset: 'slow',
  max_bitrate: '',
  output_dir: '',
  add_to_library: true,
})

const presets = [
  'ultrafast',
  'veryfast',
  'faster',
  'fast',
  'medium',
  'slow',
  'slower',
  'veryslow',
]
const resolutions = ['1920x1080', '1280x720', '854x480', '1080p', '720p']
const bitrates = ['2M', '4M', '6M', '8M']

const bySize = computed(() => form.value.mode === 'target_size')

/** 已选素材总体积，用于提示目标体积是否合理 */
const totalSourceSize = computed(() =>
  materials.value.reduce((sum, m) => sum + (Number(m.file_size) || 0), 0),
)

const targetHint = computed(() => {
  if (!bySize.value || !form.value.target_size_mb || !totalSourceSize.value) return ''
  const target = form.value.target_size_mb * 1024 * 1024
  const ratio = Math.min(1, target / totalSourceSize.value)
  return `源素材合计 ${formatBytes(totalSourceSize.value)}，预计压缩至 ${(ratio * 100).toFixed(0)}%`
})

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 20)],
  target_size_mb: [
    {
      validator: (_rule, value, callback) => {
        if (!bySize.value) {
          callback()
          return
        }
        const num = Number(value)
        if (!num || num <= 0) {
          callback(new Error('按目标体积压缩时必须填写目标体积（MB）'))
          return
        }
        if (num > 20480) {
          callback(new Error('目标体积过大，请填写 20480 MB 以内的数值'))
          return
        }
        callback()
      },
      trigger: 'change',
    },
  ],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    materials.value = []
    form.value = {
      material_ids: [],
      mode: 'crf',
      crf: 26,
      target_size_mb: null,
      resolution: '',
      preset: 'slow',
      max_bitrate: '',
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
    const payload: CompressPayload = {
      material_ids: form.value.material_ids,
      mode: form.value.mode,
      crf: bySize.value ? undefined : form.value.crf,
      target_size_mb: bySize.value ? form.value.target_size_mb : null,
      resolution: form.value.resolution.trim() || null,
      preset: form.value.preset,
      max_bitrate: form.value.max_bitrate.trim() || null,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.compress(payload, makeIdempotencyKey('compress'))
    const total = res.total ?? res.task_ids?.length ?? 0
    emit('submitted', { taskIds: res.task_ids ?? [], message: `已创建 ${total} 个画质压缩任务` })
    visible.value = false
  } catch {
    /* 业务错误已由 api 层统一提示 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="660px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="待压缩素材（1~20 条）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="20"
          :media-types="['video']"
          title="选择待压缩素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <el-form-item label="压缩模式">
        <el-radio-group v-model="form.mode">
          <el-radio-button value="crf">按质量（CRF）</el-radio-button>
          <el-radio-button value="target_size">按目标体积</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="CRF 质量（越小越清晰）">
          <el-input-number
            v-model="form.crf"
            :min="0"
            :max="51"
            :disabled="bySize"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="目标体积（MB）" prop="target_size_mb">
          <el-input-number
            v-model="form.target_size_mb"
            :min="1"
            :max="20480"
            :step="10"
            :disabled="!bySize"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="分辨率（留空保持原分辨率）">
          <el-select
            v-model="form.resolution"
            clearable
            filterable
            allow-create
            placeholder="保持原分辨率"
            style="width: 100%"
          >
            <el-option v-for="r in resolutions" :key="r" :label="r" :value="r" />
          </el-select>
        </el-form-item>

        <el-form-item label="编码预设 preset">
          <el-select v-model="form.preset" style="width: 100%">
            <el-option v-for="p in presets" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>

        <el-form-item label="最大码率 max_bitrate">
          <el-select
            v-model="form.max_bitrate"
            clearable
            filterable
            allow-create
            placeholder="不限制"
            style="width: 100%"
          >
            <el-option v-for="b in bitrates" :key="b" :label="b" :value="b" />
          </el-select>
        </el-form-item>
      </div>

      <p v-if="targetHint" class="form-tip text-xs text-muted">{{ targetHint }}</p>
      <p v-if="bySize" class="form-tip text-xs text-muted">
        按目标体积压缩需要两遍编码，耗时约为按质量压缩的 2 倍。
      </p>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「工具产出」分类">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始压缩</el-button>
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
