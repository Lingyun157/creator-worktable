<script setup lang="ts">
/**
 * GPT 二次元图去噪表单（API.md 13.12 POST /tools/anime-denoise）
 *
 * 调用本机 D:\gpt洗图 的独立 venv 与原项目模型，不复制 torch 依赖。
 * 默认方案 esrgan60_l0：先缩到 60% 用 RealESRGAN  anime-6B 重建，再缩放回原尺寸并做 L0 平滑。
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { AnimeDenoiseMethod, AnimeDenoisePayload, Material } from '@/types'

const props = withDefaults(defineProps<ToolFormProps>(), { title: 'GPT 图去噪' })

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
  method: 'esrgan60_l0' as AnimeDenoiseMethod,
  l0: 0.001,
  device: 'auto' as 'auto' | 'cuda' | 'cpu' | 'mps',
  output_dir: '',
  add_to_library: true,
})

const methods = [
  { value: 'esrgan60_l0', label: 'ESRGAN 60% + L0（推荐，默认）' },
  { value: 'esrgan60', label: 'ESRGAN 60%（不做 L0 平滑）' },
  { value: 'cugan60_l0', label: 'Real-CUGAN 60% + L0' },
  { value: 'cugan60', label: 'Real-CUGAN 60%' },
  { value: 'apisr', label: 'APISR 动漫超分' },
  { value: 'l0_0.001', label: '仅 L0 平滑（0.001）' },
  { value: 'l0_0.0005', label: '仅 L0 平滑（0.0005，更轻）' },
  { value: 'all', label: '全部 7 种方案 + 原尺寸对比图' },
]

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 20)],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))
const usesL0 = computed(() => form.value.method.includes('l0') || form.value.method === 'all')
const selectionHint = computed(() => {
  if (!materials.value.length) return ''
  return `已选 ${materials.value.length} 张图片；每张图独立跑一次，尺寸保持不变`
})

function reset() {
  materials.value = []
  form.value = {
    material_ids: [],
    method: 'esrgan60_l0',
    l0: 0.001,
    device: 'auto',
    output_dir: settingStore.settings['tools.output_dir'] ?? '',
    add_to_library: true,
  }
  formRef.value?.clearValidate()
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
    const payload: AnimeDenoisePayload = {
      material_ids: form.value.material_ids,
      method: form.value.method,
      l0: usesL0.value ? form.value.l0 : 0,
      device: form.value.device,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.animeDenoise(payload, makeIdempotencyKey('anime-denoise'))
    const total = res.total ?? res.task_ids?.length ?? 0
    emit('submitted', {
      taskIds: res.task_ids ?? [],
      message: `已创建 ${total} 个去噪任务（${methods.find((m) => m.value === form.value.method)?.label ?? form.value.method}）`,
    })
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
      <el-form-item label="待处理图片（1~20 张，仅图片素材）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="20"
          :media-types="['image']"
          title="选择要去除 GPT 噪点的图片"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <el-form-item label="去噪方案">
        <el-select v-model="form.method" style="width: 100%">
          <el-option v-for="m in methods" :key="m.value" :label="m.label" :value="m.value" />
        </el-select>
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="L0 强度（仅 *_l0 方案生效）">
          <el-input-number
            v-model="form.l0"
            :min="0"
            :max="0.05"
            :step="0.0001"
            :precision="4"
            :disabled="!usesL0"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="计算设备">
          <el-select v-model="form.device" style="width: 100%">
            <el-option label="自动（优先 NVIDIA GPU）" value="auto" />
            <el-option label="CUDA（NVIDIA）" value="cuda" />
            <el-option label="CPU（较慢）" value="cpu" />
            <el-option label="MPS（Apple Silicon）" value="mps" />
          </el-select>
        </el-form-item>
      </div>

      <p v-if="selectionHint" class="form-tip text-xs text-muted">{{ selectionHint }}</p>
      <p class="form-tip text-xs text-muted">
        纹理残留就把 L0 调到 0.0015~0.002；腮红或淡阴影被抹平则调到 0.0005~0.0007。
      </p>
      <p class="form-tip text-xs text-muted">
        「全部 7 种方案」会额外生成一张原尺寸对比图和“去噪候选”文件夹，便于挑选。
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
      <el-button type="primary" :loading="submitting" @click="submit">开始去噪</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--sp-3);
}

.form-tip {
  margin: 0 0 var(--sp-3);
  line-height: 1.6;
}
</style>
