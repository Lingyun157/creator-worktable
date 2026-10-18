<script setup lang="ts">
/**
 * 时长统计表单（API.md 13.6 POST /tools/duration，同步接口）
 * 不产生任务，直接在弹窗内以表格展示统计结果，并支持导出 CSV
 */
import { computed, ref, watch } from 'vue'
import type { FormInstance, FormRules } from 'element-plus'
import { toolApi } from '@/api'
import { MEDIA_TYPE_LABELS } from '@/types/common'
import { formatBytes, formatDuration, formatDurationText } from '@/utils/format'
import MaterialSelector from './MaterialSelector.vue'
import { materialIdsRule, type ToolFormProps } from './types'
import type { DurationStatItem, Material, MediaType } from '@/types'
import type { DurationPayload, DurationResult } from '@/types/tool'

const props = withDefaults(defineProps<ToolFormProps>(), { title: '时长统计' })

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
}>()

const MAX_BATCH = 200

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const formRef = ref<FormInstance>()
const running = ref(false)
const materials = ref<Material[]>([])
const refresh = ref(false)
const result = ref<DurationResult | null>(null)
const errorText = ref('')

const form = ref({ material_ids: [] as number[] })

const rules: FormRules = {
  material_ids: [materialIdsRule(1, MAX_BATCH)],
}

const items = computed<DurationStatItem[]>(() => result.value?.items ?? [])

const failedCount = computed(() => items.value.filter((it) => it.ok === false).length)

watch(
  () => props.modelValue,
  (open) => {
    if (!open) return
    materials.value = []
    form.value = { material_ids: [] }
    refresh.value = false
    result.value = null
    errorText.value = ''
    formRef.value?.clearValidate()
  },
)

function onMaterials(list: Material[]) {
  materials.value = list
  form.value.material_ids = list.map((m) => m.id)
}

function typeLabel(mediaType?: string): string {
  if (!mediaType) return '—'
  return MEDIA_TYPE_LABELS[mediaType as MediaType] ?? mediaType
}

function rowClass({ row }: { row: DurationStatItem }): string {
  return row.ok === false ? 'is-error' : ''
}

async function run() {
  try {
    await formRef.value?.validate()
  } catch {
    return
  }
  if (running.value) return
  running.value = true
  errorText.value = ''
  try {
    const payload: DurationPayload = {
      material_ids: form.value.material_ids,
      refresh: refresh.value,
    }
    result.value = await toolApi.duration(payload)
  } catch (e) {
    result.value = null
    errorText.value = (e as Error).message || '时长统计失败，请稍后重试'
  } finally {
    running.value = false
  }
}

/** 纯前端导出 CSV（带 BOM，Excel 直接打开不乱码） */
function exportCsv() {
  if (!items.value.length) return
  const header = ['素材ID', '标题', '时长(秒)', '时长', '体积(字节)', '体积', '分辨率', '类型', '状态']
  const rows = items.value.map((it) => [
    String(it.material_id),
    it.title ?? '',
    String(it.duration ?? ''),
    formatDuration(it.duration),
    String(it.size ?? ''),
    formatBytes(it.size),
    it.resolution ?? '',
    typeLabel(it.media_type),
    it.ok === false ? it.error || '统计失败' : '正常',
  ])
  rows.push([
    '合计',
    `${items.value.length} 条`,
    String(result.value?.total_duration ?? 0),
    formatDurationText(result.value?.total_duration ?? 0),
    String(result.value?.total_size ?? 0),
    formatBytes(result.value?.total_size ?? 0),
    '',
    '',
    failedCount.value ? `${failedCount.value} 条异常` : '全部正常',
  ])
  const csv = [header, ...rows]
    .map((line) => line.map((cell) => `"${cell.replace(/"/g, '""')}"`).join(','))
    .join('\r\n')
  const blob = new Blob([`\ufeff${csv}`], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `时长统计_${new Date().toISOString().slice(0, 10)}.csv`
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
</script>

<template>
  <el-dialog v-model="visible" :title="title" width="860px" align-center destroy-on-close>
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top">
      <el-form-item :label="`统计素材（单次最多 ${MAX_BATCH} 条，超出请分批）`" prop="material_ids">
        <MaterialSelector
          :model-value="materials"
          :multiple="true"
          :max="MAX_BATCH"
          title="选择待统计素材"
          @update:model-value="onMaterials"
        />
      </el-form-item>

      <div class="duration__actions">
        <el-switch v-model="refresh" active-text="refresh：用 ffprobe 重新读取并回写数据库" />
        <div class="duration__buttons">
          <el-button :disabled="!items.length" @click="exportCsv">
            <el-icon><Download /></el-icon>导出 CSV
          </el-button>
          <el-button type="primary" :loading="running" @click="run">
            {{ running ? '统计中…' : '开始统计' }}
          </el-button>
        </div>
      </div>
    </el-form>

    <el-alert
      v-if="errorText"
      class="duration__alert"
      type="error"
      :closable="false"
      show-icon
      :title="errorText"
    />

    <div v-if="result" class="duration__result">
      <el-table :data="items" size="small" border stripe :row-class-name="rowClass" max-height="340">
        <el-table-column prop="material_id" label="素材ID" width="90" />
        <el-table-column prop="title" label="标题" min-width="180" show-overflow-tooltip />
        <el-table-column label="时长" width="95" align="right">
          <template #default="{ row }">{{ formatDuration(row.duration) }}</template>
        </el-table-column>
        <el-table-column label="体积" width="100" align="right">
          <template #default="{ row }">{{ formatBytes(row.size) }}</template>
        </el-table-column>
        <el-table-column label="分辨率" width="120">
          <template #default="{ row }">{{ row.resolution || '—' }}</template>
        </el-table-column>
        <el-table-column label="类型" width="80">
          <template #default="{ row }">{{ typeLabel(row.media_type) }}</template>
        </el-table-column>
        <el-table-column label="状态" min-width="150">
          <template #default="{ row }">
            <span v-if="row.ok === false" class="text-rose">{{ row.error || '统计失败' }}</span>
            <span v-else class="text-emerald">正常</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="duration__total">
        <span>
          共 <strong>{{ items.length }}</strong> 条
          <template v-if="failedCount">
            ，其中 <strong class="text-rose">{{ failedCount }}</strong> 条异常
          </template>
        </span>
        <span>
          总时长 <strong class="text-primary-brand">{{ formatDurationText(result.total_duration) }}</strong>
        </span>
        <span>
          总体积 <strong class="text-primary-brand">{{ formatBytes(result.total_size) }}</strong>
        </span>
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">关闭</el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.duration__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.duration__buttons {
  display: flex;
  gap: var(--sp-2);
}

.duration__alert {
  margin-bottom: var(--sp-3);
}

.duration__result {
  margin-top: var(--sp-2);
}

.duration__total {
  display: flex;
  gap: var(--sp-6);
  flex-wrap: wrap;
  margin-top: var(--sp-3);
  padding: var(--sp-3) var(--sp-4);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  border: 1px solid var(--border-light);
  font-size: 13px;
  color: var(--text-secondary);
}

:deep(.el-table .is-error td.el-table__cell) {
  background: rgba(244, 63, 94, 0.08);
}
</style>
