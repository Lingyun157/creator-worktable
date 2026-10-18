<script setup lang="ts">
/**
 * 素材选择器：按钮 + 已选素材标签，复用 MaterialPickerDrawer
 * 供各工具表单挑选待处理的素材（支持单选 / 多选 / 类型限定）
 * 同时支持从本地电脑直接选择文件导入后加入待处理列表
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import MaterialPickerDrawer from '@/components/MaterialPickerDrawer.vue'
import { systemApi, materialApi, taskApi } from '@/api'
import { MEDIA_TYPE_LABELS } from '@/types/common'
import type { Material, MediaType } from '@/types'

const props = withDefaults(
  defineProps<{
    modelValue: Material[]
    multiple?: boolean
    max?: number
    mediaTypes?: MediaType[]
    title?: string
  }>(),
  {
    multiple: true,
    max: 50,
    mediaTypes: () => [],
    title: '选择素材',
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: Material[]): void
}>()

const pickerVisible = ref(false)
const importing = ref(false)

const selected = computed<Material[]>(() => props.modelValue ?? [])

const typeHint = computed(() => {
  if (!props.mediaTypes?.length) return ''
  return `仅限 ${props.mediaTypes.map((t) => MEDIA_TYPE_LABELS[t] ?? t).join(' / ')}`
})

function open() {
  pickerVisible.value = true
}

function onConfirm(list: Material[]) {
  emit('update:modelValue', props.multiple ? list : list.slice(0, 1))
}

function remove(id: number) {
  emit(
    'update:modelValue',
    selected.value.filter((m) => m.id !== id),
  )
}

function clearAll() {
  emit('update:modelValue', [])
}

/** 从本地电脑选择文件，导入后加入待处理列表 */
async function pickFromComputer() {
  if (importing.value) return
  importing.value = true
  try {
    // 1. 弹出系统文件选择框
    const pick = await systemApi.pickPath('files')
    if (pick.canceled || !pick.paths?.length) return

    // 2. 导入到素材库
    const imp = await materialApi.import({
      paths: pick.paths,
      mode: 'copy',
      recursive: false,
      skip_duplicate: true,
    })
    const taskId = imp.task_ids?.[0]
    if (!taskId) {
      ElMessage.error('导入任务创建失败')
      return
    }

    ElMessage.info(`正在导入 ${pick.paths.length} 个文件，请稍候...`)

    // 3. 轮询任务状态直到完成
    let materialIds: number[] = []
    // eslint-disable-next-line no-constant-condition
    while (true) {
      await new Promise((r) => setTimeout(r, 800))
      const task = await taskApi.detail(taskId)
      if (task.status === 'success') {
        materialIds = task.result?.material_ids ?? []
        break
      }
      if (task.status === 'failed' || task.status === 'canceled') {
        ElMessage.error(`导入失败：${task.error_message || '未知错误'}`)
        return
      }
    }

    if (!materialIds.length) {
      ElMessage.warning('未成功导入任何文件（可能已存在或格式不支持）')
      return
    }

    // 4. 获取素材详情
    const details = await Promise.all(materialIds.map((id) => materialApi.detail(id)))

    // 5. 追加到已选列表（去重）
    const existingIds = new Set(selected.value.map((m) => m.id))
    const merged = [...selected.value]
    for (const m of details) {
      if (!existingIds.has(m.id)) merged.push(m)
    }

    // 单选时只保留最后导入的
    const finalList = props.multiple ? merged.slice(0, props.max) : [details[0]]
    emit('update:modelValue', finalList)

    ElMessage.success(`已导入并选中 ${materialIds.length} 个素材`)
  } catch (err) {
    console.error(err)
    ElMessage.error('从电脑选择素材失败')
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <div class="mat-select">
    <div class="mat-select__bar">
      <el-button size="small" @click="open">
        <el-icon><Plus /></el-icon>
        {{ selected.length ? '重新选择' : '从素材库选择' }}
      </el-button>
      <el-button size="small" :loading="importing" @click="pickFromComputer">
        <el-icon><FolderOpened /></el-icon>
        从电脑选择
      </el-button>
      <span class="text-xs text-muted">
        已选 <strong class="text-primary-brand">{{ selected.length }}</strong>
        <template v-if="multiple"> / {{ max }}</template> 项
        <template v-if="typeHint">（{{ typeHint }}）</template>
      </span>
      <el-button v-if="selected.length" size="small" text type="primary" @click="clearAll">
        清空
      </el-button>
    </div>

    <div v-if="selected.length" class="mat-select__list wt-scroll">
      <el-tag
        v-for="m in selected"
        :key="m.id"
        closable
        disable-transitions
        class="mat-select__tag"
        @close="remove(m.id)"
      >
        {{ m.title }}
      </el-tag>
    </div>
    <p v-else class="mat-select__empty text-xs text-muted">
      尚未选择素材，可从素材库挑选，或直接从电脑选择文件导入
    </p>

    <MaterialPickerDrawer
      v-model="pickerVisible"
      :multiple="multiple"
      :max="max"
      :media-types="mediaTypes"
      :selected="selected"
      :title="title"
      @confirm="onConfirm"
    />
  </div>
</template>

<style scoped>
.mat-select {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.mat-select__bar {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.mat-select__list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-2);
  max-height: 120px;
  padding: var(--sp-2);
  border: 1px dashed var(--border-strong);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.mat-select__tag {
  max-width: 100%;
}

.mat-select__empty {
  padding: var(--sp-3);
  border: 1px dashed var(--border-strong);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  text-align: center;
}
</style>
