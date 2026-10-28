<script setup lang="ts">
/**
 * 视频补帧表单（API.md 13.11 POST /tools/interpolate）
 *
 * 运动补偿插帧（minterpolate）：把 25/30fps 素材提升到 50/60/120fps，
 * 用于慢动作回放更顺滑。支持「按原始帧率倍数」与「指定目标帧率」两种模式。
 */
import { computed, onMounted, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { useSettingStore } from '@/stores'
import { makeIdempotencyKey } from '@/utils'
import { formatBytes, formatEta } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import PathInput from '@/components/PathInput.vue'
import { materialIdsRule, outputDirPlaceholder, type ToolFormProps, type ToolFormSubmit } from './types'
import type { EnhanceEngine, InterpolateMiMode, InterpolateMode, InterpolatePayload, Material } from '@/types'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '视频补帧' })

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

const form = ref({
  material_ids: [] as number[],
  mode: 'multiplier' as InterpolateMode,
  multiplier: 2,
  target_fps: 60,
  engine: 'auto' as EnhanceEngine,
  model: 'balanced',
  mi_mode: 'mci' as InterpolateMiMode,
  // 默认走「均衡」档：vsbmc 关、me_mode=bilat、search_param=16。
  // 实测 1080P 下比「aobmc+bidir+vsbmc=1」快一倍（约 10 倍片长 vs 20 倍），肉眼差异极小。
  me_mode: 'bilat' as 'bidir' | 'bilat',
  vsbmc: false,
  search_param: 16,
  crf: 18,
  preset: 'veryfast',
  output_dir: '',
  add_to_library: true,
})

const multipliers = [2, 3, 4, 8]
const fpsOptions = [48, 50, 60, 90, 120, 144, 240]
const presets = ['ultrafast', 'veryfast', 'faster', 'fast', 'medium', 'slow', 'slower', 'veryslow']
const models = [
  { value: 'fast', label: '快速（速度快、画质一般）' },
  { value: 'balanced', label: '均衡（推荐）' },
  { value: 'quality', label: '高质量（慢）' },
]
const miModes = [
  { value: 'mci', label: '运动补偿 mci（质量最好、最慢）' },
  { value: 'blend', label: '帧混合 blend（快，可能出现重影）' },
  { value: 'dup', label: '复制帧 dup（最快，仅对齐帧率）' },
]

const useTargetFps = computed(() => form.value.mode === 'target_fps')
const useMci = computed(() => form.value.mi_mode === 'mci')

/** 源帧率提示（后端按原帧率计算倍数） */
const sourceHint = computed(() => {
  const list = materials.value
  if (!list.length) return ''
  const bytes = list.reduce((sum, m) => sum + (Number(m.file_size) || 0), 0)
  const totalDuration = list.reduce((sum, m) => sum + (Number(m.duration) || 0), 0)
  return `${list.length} 个素材，合计 ${formatBytes(bytes)}｜总时长 ${totalDuration.toFixed(1)}s`
})

const targetHint = computed(() =>
  useTargetFps.value
    ? `全部输出固定为 ${form.value.target_fps}fps`
    : `按每个素材自身帧率 × ${form.value.multiplier} 计算目标帧率（如 25fps → ${25 * form.value.multiplier}fps）`,
)

/** 补帧耗时量级提示：minterpolate 是逐帧运动估计，比普通转码慢一个数量级 */
const speedHint = computed(() => {
  if (form.value.mi_mode === 'dup') return 'dup 仅复制帧对齐帧率，几乎不耗时（不做真实插帧）。'
  if (form.value.mi_mode === 'blend') return 'blend 帧混合约 2 倍片长（1 分钟视频约 2 分钟），运动画面可能有重影。'
  const heavy = form.value.vsbmc || form.value.me_mode === 'bidir'
  return heavy
    ? '最高质量组合：1080P 下约 25~30 倍片长（1 分钟视频约需半小时）。已自动分段并行，想更快请关闭「可变块运动补偿」并改用 bilat。'
    : '均衡档：1080P 下约 15~20 倍片长（1 分钟视频约 15~20 分钟，已自动多进程分段并行）。minterpolate 逐帧做运动估计且只能用 1 个核，这已是 ffmpeg 通道的极限；追求速度建议配置 RIFE 等 AI 引擎。'
})

const engineHint = computed(() => {
  if (form.value.engine === 'ffmpeg') {
    return 'ffmpeg 通道：minterpolate 运动补偿插帧，无需额外依赖，耗时会明显长于普通转码。'
  }
  if (!aiReady.value) {
    return form.value.engine === 'ai'
      ? '尚未配置外部 AI 程序，提交会返回「工具不可用」，请先到「设置 → 创作工具」填写程序路径。'
      : '未检测到外部 AI 程序，将使用 ffmpeg（minterpolate）插帧；如需 AI 补帧请在「设置 → 创作工具」中配置程序路径。'
  }
  return '已检测到外部 AI 程序，将调用它做 AI 补帧。'
})

const rules: FormRules = {
  material_ids: [materialIdsRule(1, 20)],
  target_fps: [
    {
      validator: (_rule, value, callback) => {
        if (!useTargetFps.value) {
          callback()
          return
        }
        const num = Number(value)
        if (!num || num <= 0) {
          callback(new Error('请填写目标帧率（1~480）'))
          return
        }
        if (num > 480) {
          callback(new Error('目标帧率不能超过 480fps'))
          return
        }
        callback()
      },
      trigger: 'change',
    },
  ],
}

const outputPlaceholder = computed(() => outputDirPlaceholder(settingStore.settings['tools.output_dir']))

async function loadEngineState() {
  try {
    const data = await toolApi.list(true)
    aiReady.value = Boolean(data.enhance_engines?.interpolate_ai)
  } catch {
    aiReady.value = false
  }
}

onMounted(loadEngineState)

function reset() {
  materials.value = []
  form.value = {
    material_ids: [],
    mode: 'multiplier',
    multiplier: 2,
    target_fps: 60,
    engine: 'auto',
    model: 'balanced',
    mi_mode: 'mci',
    me_mode: 'bilat',
    vsbmc: false,
    search_param: 16,
    crf: 18,
    preset: 'veryfast',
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
    const payload: InterpolatePayload = {
      material_ids: form.value.material_ids,
      mode: form.value.mode,
      multiplier: useTargetFps.value ? undefined : form.value.multiplier,
      target_fps: useTargetFps.value ? form.value.target_fps : null,
      engine: form.value.engine,
      model: form.value.engine === 'ffmpeg' ? null : form.value.model,
      mi_mode: form.value.mi_mode,
      me_mode: form.value.me_mode,
      vsbmc: form.value.vsbmc,
      search_param: form.value.search_param,
      crf: form.value.crf,
      preset: form.value.preset,
      output_dir: form.value.output_dir.trim() || undefined,
      add_to_library: form.value.add_to_library,
    }
    const res = await toolApi.interpolate(payload, makeIdempotencyKey('interpolate'))
    const total = res.total ?? res.task_ids?.length ?? 0
    const engineLabel = res.engine === 'ai' ? 'AI' : 'ffmpeg'
    const eta = res.estimated_seconds ? `，预计耗时 ${formatEta(res.estimated_seconds)}` : ''
    emit('submitted', {
      taskIds: res.task_ids ?? [],
      message: `已创建 ${total} 个视频补帧任务（${engineLabel} 引擎${eta}）`,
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
      <el-form-item label="待处理素材（1~20 条，仅视频）" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="20"
          :media-types="['video']"
          title="选择待补帧视频"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <el-form-item label="补帧方式">
        <el-radio-group v-model="form.mode">
          <el-radio-button value="multiplier">按原帧率倍数</el-radio-button>
          <el-radio-button value="target_fps">指定目标帧率</el-radio-button>
        </el-radio-group>
      </el-form-item>

      <div class="form-grid">
        <el-form-item label="帧率倍数">
          <el-select v-model="form.multiplier" :disabled="useTargetFps" style="width: 100%">
            <el-option v-for="m in multipliers" :key="m" :label="`${m}x`" :value="m" />
          </el-select>
        </el-form-item>

        <el-form-item label="目标帧率（fps）" prop="target_fps">
          <el-select
            v-model="form.target_fps"
            :disabled="!useTargetFps"
            filterable
            allow-create
            style="width: 100%"
          >
            <el-option v-for="f in fpsOptions" :key="f" :label="`${f} fps`" :value="f" />
          </el-select>
        </el-form-item>

        <el-form-item label="插帧算法">
          <el-select v-model="form.mi_mode" style="width: 100%">
            <el-option v-for="m in miModes" :key="m.value" :label="m.label" :value="m.value" />
          </el-select>
        </el-form-item>

        <el-form-item label="执行引擎">
          <el-select v-model="form.engine" style="width: 100%">
            <el-option label="自动（有 AI 用 AI，否则 ffmpeg）" value="auto" />
            <el-option label="ffmpeg（minterpolate）" value="ffmpeg" />
            <el-option label="外部 AI 程序" value="ai" />
          </el-select>
        </el-form-item>

        <el-form-item label="运动估计方向">
          <el-select v-model="form.me_mode" :disabled="!useMci" style="width: 100%">
            <el-option label="双向 bidir（质量更好）" value="bidir" />
            <el-option label="双向对称 bilat（更快）" value="bilat" />
          </el-select>
        </el-form-item>

        <el-form-item label="搜索精度 search_param">
          <el-input-number
            v-model="form.search_param"
            :min="4"
            :max="64"
            :step="4"
            controls-position="right"
            :disabled="!useMci"
            style="width: 100%"
          />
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

      <el-form-item label="可变块运动补偿 vsbmc（更准但更慢）">
        <el-switch v-model="form.vsbmc" :disabled="!useMci" />
      </el-form-item>

      <p v-if="sourceHint" class="form-tip text-xs text-muted">{{ sourceHint }}</p>
      <p class="form-tip text-xs text-muted">{{ targetHint }}</p>
      <p class="form-tip text-xs text-muted">{{ speedHint }}</p>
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
      <el-button type="primary" :loading="submitting" @click="submit">开始补帧</el-button>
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
