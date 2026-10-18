<script setup lang="ts">
/**
 * 视频超分辨率表单（API.md 13.10 POST /tools/upscale）
 *
 * 放大方式二选一：按倍率（2x/3x/4x）或按目标分辨率（1080P/4K）。
 * 引擎 auto 时：已配置外部 AI 程序则用 AI，否则用 ffmpeg（lanczos）放大。
 */
import { computed, onMounted, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import { formatBytes } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { EnhanceEngine, Material, UpscalePayload } from '@/types'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '视频超分' })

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
const aiReady = ref(false)

/** 放大方式：倍率 / 目标分辨率 */
const sizeMode = ref<'scale' | 'resolution'>('scale')

const form = ref({
  material_ids: [] as number[],
  scale: 2,
  target_resolution: '1080p',
  engine: 'auto' as EnhanceEngine,
  model: 'balanced',
  sharpen: true,
  crf: 18,
  preset: 'medium',
  output_dir: '',
  add_to_library: true,
})

const scales = [2, 3, 4]
const resolutions = ['720p', '1080p', '2k', '4k']
const presets = ['ultrafast', 'veryfast', 'faster', 'fast', 'medium', 'slow', 'slower', 'veryslow']
const models = [
  { value: 'fast', label: '快速（速度快、画质一般）' },
  { value: 'balanced', label: '均衡（推荐）' },
  { value: 'quality', label: '高质量（慢）' },
]

const byResolution = computed(() => sizeMode.value === 'resolution')

/** 已选素材的源分辨率提示 */
const sourceHint = computed(() => {
  const first = materials.value[0]
  if (!first) return ''
  const size = first.width && first.height ? `${first.width}×${first.height}` : '未知分辨率'
  const bytes = materials.value.reduce((sum, m) => sum + (Number(m.file_size) || 0), 0)
  return `源素材：${size}${materials.value.length > 1 ? ` 等 ${materials.value.length} 个` : ''}，合计 ${formatBytes(bytes)}`
})

const targetHint = computed(() => {
  if (byResolution.value) return `输出分辨率固定为 ${form.value.target_resolution}，与源分辨率无关`
  const first = materials.value[0]
  if (!first?.width || !first?.height) return ''
  return `预计输出 ${first.width * form.value.scale}×${first.height * form.value.scale}`
})

const engineHint = computed(() => {
  if (form.value.engine === 'ffmpeg') return 'ffmpeg 通道：使用 lanczos 插值放大，不生成新细节，速度最快。'
  if (!aiReady.value) {
    return form.value.engine === 'ai'
      ? '尚未配置外部 AI 程序，提交会返回「工具不可用」，请先到「设置 → 创作工具」填写程序路径。'
      : '未检测到外部 AI 程序，将使用 ffmpeg（lanczos）放大；如需 AI 画质请在「设置 → 创作工具」中配置程序路径。'
  }
  return '已检测到外部 AI 程序，将调用它做 AI 超分。'
})

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 20)],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

async function loadEngineState() {
  try {
    const data = await toolApi.list(true)
    aiReady.value = Boolean(data.enhance_engines?.upscale_ai)
  } catch {
    aiReady.value = false
  }
}

onMounted(loadEngineState)

function reset() {
  materials.value = []
  sizeMode.value = 'scale'
  form.value = {
    material_ids: [],
    scale: 2,
    target_resolution: '1080p',
    engine: 'auto',
    model: 'balanced',
    sharpen: true,
    crf: 18,
    preset: 'medium',
    output_dir: settingStore.settings['tools.output_dir'] ?? '',
    add_to_library: true,
  }
  formRef.value?.clearValidate()
  void loadEngineState()
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset()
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
    const payload: UpscalePayload = {
      material_ids: form.value.material_ids,
      scale: byResolution.value ? undefined : form.value.scale,
      target_resolution: byResolution.value ? form.value.target_resolution : null,
      engine: form.value.engine,
      model: form.value.engine === 'ffmpeg' ? null : form.value.model,
      sharpen: form.value.sharpen,
      crf: form.value.crf,
      preset: form.value.preset,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.upscale(payload, makeIdempotencyKey('upscale'))
    const total = res.total ?? res.task_ids?.length ?? 0
    const engineLabel = res.engine === 'ai' ? 'AI' : 'ffmpeg'
    emit('submitted', { taskIds: res.task_ids ?? [], message: `已创建 ${total} 个视频超分任务（${engineLabel} 引擎）` })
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
      <el-form-item label="待处理素材（1~20 条，仅视频）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="20"
          :media-types="['video']"
          title="选择待超分视频"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <el-form-item label="放大方式">
        <el-radio-group v-model="sizeMode">
          <el-radio-button value="scale">按倍率</el-radio-button>
          <el-radio-button value="resolution">按目标分辨率</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="放大倍率">
          <el-select v-model="form.scale" :disabled="byResolution" style="width: 100%">
            <el-option v-for="s in scales" :key="s" :label="`${s}x`" :value="s" />
          </el-select>
        </el-form-item>

        <el-form-item label="目标分辨率">
          <el-select v-model="form.target_resolution" :disabled="!byResolution" style="width: 100%">
            <el-option v-for="r in resolutions" :key="r" :label="r" :value="r" />
          </el-select>
        </el-form-item>

        <el-form-item label="执行引擎">
          <el-select v-model="form.engine" style="width: 100%">
            <el-option label="自动（有 AI 用 AI，否则 ffmpeg）" value="auto" />
            <el-option label="ffmpeg（lanczos 插值）" value="ffmpeg" />
            <el-option label="外部 AI 程序" value="ai" />
          </el-select>
        </el-form-item>

        <el-form-item label="AI 模型档位">
          <el-select v-model="form.model" :disabled="form.engine === 'ffmpeg'" style="width: 100%">
            <el-option v-for="m in models" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="画质 CRF（越小越清晰）">
          <el-input-number v-model="form.crf" :min="0" :max="51" controls-position="right" style="width: 100%" />
        </el-form-item>

        <el-form-item label="编码预设 preset">
          <el-select v-model="form.preset" style="width: 100%">
            <el-option v-for="p in presets" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>
      </div>

      <el-form-item label="放大后锐化（减轻插值发虚）">
        <el-switch v-model="form.sharpen" />
      </el-form-item>

      <p v-if="sourceHint" class="form-tip text-xs text-muted">{{ sourceHint }}</p>
      <p v-if="targetHint" class="form-tip text-xs text-muted">{{ targetHint }}</p>
      <p class="form-tip text-xs text-muted">{{ engineHint }}</p>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「工具产出」分类">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始超分</el-button>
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
