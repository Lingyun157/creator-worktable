<script setup lang="ts">
/**
 * 封面裁剪表单（API.md 13.8 POST /tools/crop-cover）
 * 视频素材（自动抽帧）与本地图片路径二选一，适配 B站 16:9 / 抖音 9:16
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { CropMode, Material } from '@/types'
import type { CropCoverPayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '封面裁剪' })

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
  image_path: '',
  ratio: '16:9',
  width: null as number | null,
  height: null as number | null,
  mode: 'cover' as CropMode,
  anchor: 'center',
  timestamp: 0,
  format: 'jpg',
  output_dir: '',
  add_to_library: true,
})

const ratios = [
  { value: '16:9', label: '16:9（B站封面）' },
  { value: '9:16', label: '9:16（抖音竖版）' },
  { value: '1:1', label: '1:1（方图）' },
  { value: '4:3', label: '4:3' },
  { value: 'custom', label: 'custom（自定义宽高）' },
]
const anchors = [
  { value: 'center', label: '居中 center' },
  { value: 'top', label: '顶部 top' },
  { value: 'bottom', label: '底部 bottom' },
  { value: 'left', label: '左侧 left' },
  { value: 'right', label: '右侧 right' },
  { value: 'top-left', label: '左上 top-left' },
  { value: 'top-right', label: '右上 top-right' },
  { value: 'bottom-left', label: '左下 bottom-left' },
  { value: 'bottom-right', label: '右下 bottom-right' },
]
const modes = [
  { value: 'cover', label: 'cover 裁剪填充' },
  { value: 'contain', label: 'contain 等比缩放留边' },
  { value: 'stretch', label: 'stretch 拉伸铺满' },
]
const formats = ['jpg', 'png', 'webp']

const isCustom = computed(() => form.value.ratio === 'custom')
const hasSource = computed(
  () => form.value.material_ids.length > 0 || form.value.image_path.trim().length > 0,
)
const fromVideo = computed(() => form.value.material_ids.length > 0)

const rules: FormRules = {
  image_path: [
    {
      validator: (_rule, value, callback) => {
        if (form.value.material_ids.length > 0 || String(value ?? '').trim()) {
          callback()
          return
        }
        callback(new Error('请选择视频素材或填写本地图片路径（二选一）'))
      },
      trigger: 'change',
    },
  ],
  width: [
    {
      validator: (_rule, value, callback) => {
        if (!isCustom.value) {
          callback()
          return
        }
        callback(Number(value) > 0 ? undefined : new Error('自定义比例时需填写宽度（px）'))
      },
      trigger: 'change',
    },
  ],
  height: [
    {
      validator: (_rule, value, callback) => {
        if (!isCustom.value) {
          callback()
          return
        }
        callback(Number(value) > 0 ? undefined : new Error('自定义比例时需填写高度（px）'))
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
      image_path: '',
      ratio: '16:9',
      width: null,
      height: null,
      mode: 'cover',
      anchor: 'center',
      timestamp: 0,
      format: 'jpg',
      output_dir: settingStore.settings['tools.output_dir'] ?? '',
      add_to_library: true,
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
  if (!hasSource.value) {
    try {
      await formRef.value?.validateField('image_path')
    } catch {
      /* 校验信息已展示在表单项上 */
    }
    return
  }
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  if (submitting.value) return
  submitting.value = true
  try {
    const videoId = form.value.material_ids[0]
    const payload: CropCoverPayload = {
      material_id: videoId ?? null,
      image_path: videoId ? null : form.value.image_path.trim() || null,
      ratio: form.value.ratio,
      width: isCustom.value ? form.value.width : null,
      height: isCustom.value ? form.value.height : null,
      mode: form.value.mode,
      anchor: form.value.anchor,
      timestamp: videoId ? form.value.timestamp : 0,
      format: form.value.format,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.cropCover(payload, makeIdempotencyKey('crop-cover'))
    const total = res.total ?? res.task_ids?.length ?? 1
    emit('submitted', { taskIds: res.task_ids ?? [], message: `已创建 ${total} 个封面裁剪任务` })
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
      <el-form-item label="来源一：视频素材（自动抽帧，单选）">
        <MaterialSelector
          :model-value="materials"
          :multiple="false"
          :max="1"
          :media-types="['video']"
          title="选择视频素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <el-form-item label="来源二：本地图片绝对路径" prop="image_path">
        <PathInput
          v-model="form.image_path"
          mode="file"
          :disabled="fromVideo"
          placeholder="如 D:\素材\封面.png"
        />
      </el-form-item>

      <p class="form-tip text-xs text-muted">
        两个来源二选一；已选择视频素材时将以抽帧结果为准。
      </p>

      <div class="form-grid">
        <el-form-item label="裁剪比例">
          <el-select v-model="form.ratio" style="width: 100%">
            <el-option v-for="r in ratios" :key="r.value" :label="r.label" :value="r.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="裁剪模式">
          <el-select v-model="form.mode" style="width: 100%">
            <el-option v-for="m in modes" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="自定义宽度（px）" prop="width">
          <el-input-number
            v-model="form.width"
            :min="16"
            :max="8192"
            :disabled="!isCustom"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="自定义高度（px）" prop="height">
          <el-input-number
            v-model="form.height"
            :min="16"
            :max="8192"
            :disabled="!isCustom"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="裁剪锚点">
          <el-select v-model="form.anchor" style="width: 100%">
            <el-option v-for="a in anchors" :key="a.value" :label="a.label" :value="a.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="输出格式">
          <el-select v-model="form.format" style="width: 100%">
            <el-option v-for="f in formats" :key="f" :label="f.toUpperCase()" :value="f" />
          </el-select>
        </el-form-item>

        <el-form-item label="抽帧时间点（秒）">
          <el-input-number
            v-model="form.timestamp"
            :min="0"
            :precision="2"
            :step="1"
            :disabled="!fromVideo"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>
      </div>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「封面素材」">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始裁剪</el-button>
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
