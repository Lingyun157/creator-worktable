<script setup lang="ts">
/**
 * 格式转换表单（API.md 13.2 POST /tools/convert）
 * 视频转 MP4 / 音频转 MP3，支持批量（1~50 条）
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
import type { ConvertPayload } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '格式转换' })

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
  container: 'mp4',
  video_codec: 'copy',
  audio_codec: 'aac',
  crf: 23,
  preset: 'medium',
  resolution: '',
  audio_bitrate: '192k',
  output_dir: '',
  add_to_library: true,
})

const containers = ['mp4', 'mkv', 'mov', 'mp3', 'wav', 'm4a', 'gif']
const videoCodecs = ['copy', 'h264', 'h265', 'vp9']
const audioCodecs = ['copy', 'aac', 'mp3', 'opus']
const presets = [
  'ultrafast',
  'superfast',
  'veryfast',
  'faster',
  'fast',
  'medium',
  'slow',
  'slower',
  'veryslow',
]
const bitrates = ['128k', '192k', '320k']
const resolutions = ['1920x1080', '1080p', '720p', '1280x720', '854x480']

/** video_codec=copy 时无需 crf / preset */
const copyMode = computed(() => form.value.video_codec === 'copy')
/** 纯音频容器 */
const audioContainer = computed(() => ['mp3', 'wav', 'm4a'].includes(form.value.container))

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 50)],
  container: [{ required: true, message: '请选择输出容器', trigger: 'change' }],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    materials.value = []
    form.value = {
      material_ids: [],
      container: 'mp4',
      video_codec: 'copy',
      audio_codec: 'aac',
      crf: 23,
      preset: 'medium',
      resolution: '',
      audio_bitrate: '192k',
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
    const payload: ConvertPayload = {
      material_ids: form.value.material_ids,
      container: form.value.container,
      video_codec: audioContainer.value ? 'copy' : form.value.video_codec,
      audio_codec: form.value.audio_codec,
      resolution: form.value.resolution.trim() || null,
      audio_bitrate: form.value.audio_bitrate,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    if (!copyMode.value && !audioContainer.value) {
      payload.crf = form.value.crf
      payload.preset = form.value.preset
    }
    const res = await toolApi.convert(payload, makeIdempotencyKey('convert'))
    const total = res.total ?? res.task_ids?.length ?? 0
    emit('submitted', { taskIds: res.task_ids ?? [], message: `已创建 ${total} 个格式转换任务` })
    visible.value = false
  } catch {
    /* 业务错误已由 api 层统一提示 */
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="680px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item label="待转换素材（1~50 条）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="50"
          title="选择待转换素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="输出容器" prop="container">
          <el-select v-model="form.container" style="width: 100%">
            <el-option v-for="c in containers" :key="c" :label="c.toUpperCase()" :value="c" />
          </el-select>
        </el-form-item>

        <el-form-item label="视频编码">
          <el-select
            v-model="form.video_codec"
            :disabled="audioContainer"
            style="width: 100%"
          >
            <el-option
              v-for="c in videoCodecs"
              :key="c"
              :label="c === 'copy' ? 'copy（不重编码，最快）' : c"
              :value="c"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="音频编码">
          <el-select v-model="form.audio_codec" style="width: 100%">
            <el-option
              v-for="c in audioCodecs"
              :key="c"
              :label="c === 'copy' ? 'copy（保持原音频）' : c"
              :value="c"
            />
          </el-select>
        </el-form-item>

        <el-form-item label="音频码率">
          <el-select v-model="form.audio_bitrate" style="width: 100%">
            <el-option v-for="b in bitrates" :key="b" :label="b" :value="b" />
          </el-select>
        </el-form-item>

        <el-form-item label="CRF 质量（越小越清晰）">
          <el-input-number
            v-model="form.crf"
            :min="0"
            :max="51"
            :disabled="copyMode || audioContainer"
            controls-position="right"
            style="width: 100%"
          />
        </el-form-item>

        <el-form-item label="编码预设 preset">
          <el-select
            v-model="form.preset"
            :disabled="copyMode || audioContainer"
            style="width: 100%"
          >
            <el-option v-for="p in presets" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>

        <el-form-item label="分辨率（留空保持原分辨率）">
          <el-select
            v-model="form.resolution"
            clearable
            filterable
            allow-create
            :disabled="audioContainer"
            placeholder="保持原分辨率"
            style="width: 100%"
          >
            <el-option v-for="r in resolutions" :key="r" :label="r" :value="r" />
          </el-select>
        </el-form-item>
      </div>

      <el-form-item label="输出目录">
        <PathInput v-model="form.output_dir" mode="directory" :placeholder="outputPlaceholder" />
      </el-form-item>

      <el-form-item label="产出自动入库到「工具产出」分类">
        <el-switch v-model="form.add_to_library" />
      </el-form-item>

      <p v-if="copyMode && !audioContainer" class="form-tip text-xs text-muted">
        当前视频编码为 copy（直接封装、不重编码），CRF 与 preset 不生效。
      </p>
    </el-form>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">开始转换</el-button>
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
  margin: calc(-1 * var(--sp-2)) 0 var(--sp-2);
}
</style>
