<script setup lang="ts">
/**
 * 片段截取表单（API.md 13.3 POST /tools/trim）
 * 时间输入支持 "01:23" / "1:02:03" / "83.5" 三种写法，前端解析为秒
 */
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey, parseTimeToSeconds } from '@/utils'
import { formatDuration } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { Material, TrimMode } from '@/types'
import type { TrimPayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '片段截取' })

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
  start: '00:00',
  end: '',
  mode: 'fast' as TrimMode,
  output_format: '',
  reencode: false,
  output_dir: '',
  add_to_library: true,
})

const INVALID_RANGE = '截取区间无效：end 必须大于 start'

const startSeconds = computed(() => parseTimeToSeconds(form.value.start))
const endSeconds = computed(() => parseTimeToSeconds(form.value.end))

const sourceDuration = computed(() => materials.value[0]?.duration ?? 0)

const modeOptions: { value: TrimMode; label: string; hint: string }[] = [
  { value: 'fast', label: 'fast（关键帧对齐，秒级完成）', hint: '起止点会吸附到最近关键帧' },
  { value: 'precise', label: 'precise（精确到帧，需重编码）', hint: '结果精确但耗时更长' },
]

const currentHint = computed(() => modeOptions.find((m) => m.value === form.value.mode)?.hint ?? '')

function validateTime(value: string, label: string): string | null {
  if (!value.trim()) return `请输入${label}`
  const sec = parseTimeToSeconds(value)
  if (sec === null || sec < 0) return '时间格式不正确，支持 01:23 / 1:02:03 / 83.5'
  return null
}

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 1)],
  start: [
    {
      validator: (_rule, value, callback) => {
        const msg = validateTime(String(value ?? ''), '起始时间')
        callback(msg ? new Error(msg) : undefined)
      },
      trigger: 'blur',
    },
  ],
  end: [
    {
      validator: (_rule, value, callback) => {
        const msg = validateTime(String(value ?? ''), '结束时间')
        if (msg) {
          callback(new Error(msg))
          return
        }
        if (startSeconds.value !== null && endSeconds.value !== null && endSeconds.value <= startSeconds.value) {
          callback(new Error(INVALID_RANGE))
          return
        }
        callback()
      },
      trigger: 'blur',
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
      start: '00:00',
      end: '',
      mode: 'fast',
      output_format: '',
      reencode: false,
      output_dir: settingStore.settings['tools.output_dir'] ?? '',
      add_to_library: true,
    }
    formRef.value?.clearValidate()
  },
)

watch(
  () => form.value.reencode,
  (on) => {
    if (on) form.value.mode = 'precise'
  },
)

function onMaterials(list: Material[]) {
  const one = list.slice(0, 1)
  materials.value = one
  form.value.material_ids = one.map((m) => m.id)
}

/** 一键填入素材完整时长 */
function fillFull() {
  if (sourceDuration.value > 0) form.value.end = sourceDuration.value.toFixed(2)
}

async function submit() {
  const start = startSeconds.value
  const end = endSeconds.value
  if (start === null || end === null || end <= start) {
    ElMessage.error(INVALID_RANGE)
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
    const payload: TrimPayload = {
      material_id: form.value.material_ids[0],
      start,
      end,
      mode: form.value.reencode ? 'precise' : form.value.mode,
      output_format: form.value.output_format.trim() || undefined,
      reencode: form.value.reencode,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.trim(payload, makeIdempotencyKey('trim'))
    const extra = res.expected_duration ? `，预计时长 ${formatDuration(res.expected_duration)}` : ''
    emit('submitted', { taskIds: [res.task_id], message: `已创建 1 个片段截取任务${extra}` })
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
      <el-form-item label="源素材（视频或音频，单选）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="false"
          :max="1"
          :media-types="['video', 'audio']"
          title="选择源素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="起始时间" prop="start">
          <el-input v-model="form.start" placeholder="00:00 或 12.5" clearable>
            <template #append>
              <span class="text-xs">{{ startSeconds ?? '—' }}s</span>
            </template>
          </el-input>
        </el-form-item>

        <el-form-item label="结束时间" prop="end">
          <el-input v-model="form.end" placeholder="01:23 或 83.5" clearable>
            <template #append>
              <span class="text-xs">{{ endSeconds ?? '—' }}s</span>
            </template>
          </el-input>
        </el-form-item>
      </div>

      <p class="form-tip text-xs text-muted">
        支持 <code>01:23</code> / <code>1:02:03</code> / <code>83.5</code> 三种写法，已自动换算为秒。
        <template v-if="sourceDuration > 0">
          当前素材时长 {{ formatDuration(sourceDuration) }}，结束时间不得超过素材时长。
        </template>
        <el-button v-if="sourceDuration > 0" size="small" text type="primary" @click="fillFull">
          填入完整时长
        </el-button>
      </p>

      <div class="form-grid">
        <el-form-item label="截取模式">
          <el-select v-model="form.mode" :disabled="form.reencode" style="width: 100%">
            <el-option
              v-for="m in modeOptions"
              :key="m.value"
              :label="m.label"
              :value="m.value"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="输出格式（留空同源）">
          <el-select
            v-model="form.output_format"
            clearable
            filterable
            allow-create
            placeholder="同源格式"
            style="width: 100%"
          >
            <el-option v-for="f in ['mp4', 'mkv', 'mov', 'mp3', 'wav', 'm4a']" :key="f" :label="f" :value="f" />
          </el-select>
        </el-form-item>
      </div>

      <el-form-item>
        <el-switch v-model="form.reencode" active-text="强制重编码（等价 precise）" />
      </el-form-item>
      <p v-if="currentHint" class="form-tip text-xs text-muted">{{ currentHint }}</p>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「工具产出」分类">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始截取</el-button>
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
  line-height: 1.8;
}

.form-tip code {
  padding: 1px 5px;
  border-radius: var(--r-xs);
  background: var(--bg-sunken);
  font-size: 11.5px;
}
</style>
