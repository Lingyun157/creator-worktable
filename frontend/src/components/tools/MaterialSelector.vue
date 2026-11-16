<script setup lang="ts">
/**
 * 素材选择器：按钮 + 已选素材标签，复用 MaterialPickerDrawer
 * 供各工具表单挑选待处理的素材（支持单选 / 多选 / 类型限定）
 * 同时支持从本地电脑直接选择文件导入后加入待处理列表
 */
import { computed, nextTick, ref } from 'vue'
import { ElMessage } from 'element-plus'
import MaterialPickerDrawer from '@/components/MaterialPickerDrawer.vue'
import FileDropZone from '@/components/FileDropZone.vue'
import { collectDroppedFiles } from '@/utils/upload'
import type { UploadedFile } from '@/utils/upload'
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
const dropVisible = ref(false)
const dropFiles = ref<UploadedFile[]>([])
const dropzone = ref<InstanceType<typeof FileDropZone> | null>(null)
const dragging = ref(false)
const importingUploads = ref(false)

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

/** 打开统一「拖入 + 点击」上传通道；带文件时直接开始上传 */
async function openDrop(files: File[] = []) {
  dropVisible.value = true
  if (!files.length) return
  await nextTick()
  await nextTick()
  void dropzone.value?.addFiles(files)
}

function onDragOver(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  dragging.value = true
}

function onDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  dragging.value = false
}

async function onDrop(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  dragging.value = false
  const files = await collectDroppedFiles(e, props.max)
  if (files.length) await openDrop(files)
}

/** 拖入的文件同步入库并追加到待处理列表 */
async function confirmDrop() {
  const ids = dropFiles.value.filter((f) => f.supported && f.upload_id).map((f) => f.upload_id)
  if (!ids.length) {
    ElMessage.warning('请先拖入或选择可导入的媒体文件')
    return
  }
  importingUploads.value = true
  try {
    const res = await materialApi.importUploads({
      upload_ids: ids, mode: 'copy', wait: true, skip_duplicate: true,
    })
    const materialIds = res.material_ids ?? []
    if (!materialIds.length) {
      ElMessage.warning('未成功导入任何文件（可能已存在或格式不支持）')
      return
    }
    const details = await Promise.all(materialIds.map((id) => materialApi.detail(id)))
    const existing = new Set(selected.value.map((m) => m.id))
    const merged = [...selected.value]
    for (const m of details) if (!existing.has(m.id)) merged.push(m)
    emit('update:modelValue', props.multiple ? merged.slice(0, props.max) : [details[0]])
    ElMessage.success(`已导入并选中 ${materialIds.length} 个素材`)
    dropVisible.value = false
    dropFiles.value = []
    dropzone.value?.clear()
  } catch (err) {
    ElMessage.error((err as Error).message || '导入失败')
  } finally {
    importingUploads.value = false
  }
}

/** 次要通道：直接浏览本机路径（无需上传，适合超大目录） */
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
  <div
    class="mat-select"
    :class="{ 'is-dropping': dragging }"
    data-dropzone
    @dragover="onDragOver"
    @dragleave="onDragLeave"
    @drop="onDrop"
  >
    <div class="mat-select__bar">
      <el-button size="small" @click="open">
        {{ selected.length ? '重新选择' : '从素材库选择' }}
      </el-button>
      <el-button size="small" type="primary" @click="openDrop()">拖入 / 选择文件</el-button>
      <el-button size="small" :loading="importing" @click="pickFromComputer">
        浏览本机路径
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
      尚未选择素材，可直接把文件拖到这里，或从素材库 / 本机挑选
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

    <el-dialog v-model="dropVisible" title="拖入素材并加入待处理列表" width="620px" destroy-on-close>
      <FileDropZone
        ref="dropzone"
        v-model="dropFiles"
        title="拖拽文件或文件夹到这里，或点击选择"
        subtitle="上传后立即解析媒体信息，确认后同步入库并自动选中"
        accept="video/*,audio/*,image/*,.mkv,.mov,.webm"
        :max-files="max"
        :show-list="true"
      />
      <template #footer>
        <el-button @click="dropVisible = false">取消</el-button>
        <el-button type="primary" :loading="importingUploads" @click="confirmDrop">
          导入并选中 {{ dropFiles.filter((f) => f.supported).length }} 个文件
        </el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.mat-select {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  padding: 2px;
  border-radius: var(--r-md);
  transition: background var(--dur-fast);
}

.mat-select.is-dropping {
  background: var(--brand-primary-soft);
  outline: 1.5px dashed var(--brand-primary);
  outline-offset: 4px;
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
