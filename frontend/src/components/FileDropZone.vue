<script setup lang="ts">
/**
 * 全站统一文件导入区：拖入文件 / 文件夹，或点击选择。
 *
 * 布局与交互借鉴 Frame Studio：大拖放区 → 实时上传进度 → ffprobe 探测信息卡
 * → 已导入列表。所有涉及「添加素材 / 上传文件」的入口都复用本组件，
 * 通过 uploader 注入不同的后端通道（默认走 /uploads 统一暂存区）。
 */
import { ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import {
  collectDroppedFiles,
  deleteUpload,
  filterByAccept,
  readableSize,
  uploadFile,
  type DropUploader,
  type UploadedFile,
} from '@/utils/upload'

const props = withDefaults(
  defineProps<{
    modelValue?: UploadedFile[]
    title?: string
    subtitle?: string
    accept?: string
    multiple?: boolean
    /** 允许选择 / 拖入整个文件夹 */
    directory?: boolean
    maxFiles?: number
    maxSizeMb?: number
    compact?: boolean
    /** 是否展示 ffprobe 探测信息卡 */
    showProbe?: boolean
    /** 是否展示已导入文件列表 */
    showList?: boolean
    /** 移除列表项时是否一并删除后端暂存文件 */
    deleteRemote?: boolean
    disabled?: boolean
    /** 自定义上传通道，如自定义皮肤槽位 */
    uploader?: DropUploader
    /** 自定义上传通道没有 upload_id，隐藏「暂存」相关文案 */
    hideStorageHint?: boolean
  }>(),
  {
    modelValue: () => [],
    title: '拖拽文件到这里，或点击选择',
    subtitle: '支持视频 / 音频 / 图片，大文件也可以，上传全程在本机完成',
    accept: '',
    multiple: true,
    directory: true,
    maxFiles: 200,
    maxSizeMb: 4096,
    compact: false,
    showProbe: true,
    showList: true,
    deleteRemote: false,
    disabled: false,
    uploader: undefined,
    hideStorageHint: false,
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: UploadedFile[]): void
  (e: 'uploaded', item: UploadedFile): void
  (e: 'removed', item: UploadedFile): void
  (e: 'error', message: string): void
}>()

interface QueueItem {
  key: string
  name: string
  size: number
  ratio: number
  status: 'uploading' | 'done' | 'error'
  error: string
}

const isDragging = ref(false)
const busy = ref(false)
const queue = ref<QueueItem[]>([])
const items = ref<UploadedFile[]>([...(props.modelValue ?? [])])
const fileInput = ref<HTMLInputElement | null>(null)
const dirInput = ref<HTMLInputElement | null>(null)

watch(
  () => props.modelValue,
  (next) => {
    items.value = [...(next ?? [])]
  },
  { deep: true },
)

function sync() {
  emit('update:modelValue', [...items.value])
}

function openPicker() {
  if (props.disabled) return
  fileInput.value?.click()
}

function openDirPicker() {
  if (props.disabled || !props.directory) return
  dirInput.value?.click()
}

function onInputChange(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files ?? [])
  input.value = ''
  if (files.length) void addFiles(files)
}

async function onDragOver(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  if (!props.disabled) isDragging.value = true
}

function onDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false
}

async function onDrop(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false
  if (props.disabled) return
  const files = await collectDroppedFiles(e, props.maxFiles)
  if (files.length) void addFiles(files)
}

async function addFiles(input: File[] | FileList) {
  let list = Array.from(input)
  if (!props.multiple) list = list.slice(0, 1)

  const accepted = filterByAccept(list, props.accept)
  if (accepted.length < list.length) {
    const msg = `已忽略 ${list.length - accepted.length} 个不符合格式要求的文件`
    ElMessage({ message: msg, type: 'warning' })
    emit('error', msg)
  }
  list = accepted

  const tooLarge = list.filter((f) => f.size > props.maxSizeMb * 1024 * 1024)
  if (tooLarge.length) {
    const msg = `${tooLarge.length} 个文件超过 ${props.maxSizeMb}MB 上限`
    ElMessage({ message: msg, type: 'warning' })
    emit('error', msg)
    list = list.filter((f) => f.size <= props.maxSizeMb * 1024 * 1024)
  }

  const room = Math.max(0, props.maxFiles - items.value.length - queue.value.length)
  if (list.length > room) {
    ElMessage({ message: `最多可添加 ${props.maxFiles} 个文件，多余的已忽略`, type: 'warning' })
    list = list.slice(0, room)
  }
  if (!list.length) return

  busy.value = true
  try {
    // 串行上传：进度可逐条辨认，也避免多个大文件同时打满磁盘 IO
    for (const file of list) {
      const entry: QueueItem = {
        key: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        name: file.name,
        size: file.size,
        ratio: 0,
        status: 'uploading',
        error: '',
      }
      queue.value.push(entry)
      try {
        const result = await (props.uploader ?? uploadFile)(
          file,
          (ratio) => {
            entry.ratio = ratio
          },
        )
        entry.status = 'done'
        entry.ratio = 1
        items.value = [...items.value, result]
        sync()
        emit('uploaded', result)
      } catch (err) {
        entry.status = 'error'
        entry.error = (err as Error).message || '上传失败'
        emit('error', entry.error)
      }
    }
  } finally {
    busy.value = false
    // 保留已完成 / 失败条目一小段时间供查看，再自动收起进度列表
    window.setTimeout(() => {
      queue.value = queue.value.filter((q) => q.status === 'uploading')
    }, 6000)
  }
}

async function remove(index: number) {
  const [target] = items.value.splice(index, 1)
  if (!target) return
  sync()
  emit('removed', target)
  if (props.deleteRemote && target.upload_id && !props.uploader) {
    void deleteUpload(target.upload_id).catch(() => undefined)
  }
}

function clear() {
  if (!items.value.length) return
  if (props.deleteRemote && !props.uploader) {
    for (const item of items.value) {
      if (item.upload_id) void deleteUpload(item.upload_id).catch(() => undefined)
    }
  }
  items.value = []
  queue.value = []
  sync()
}

function probeCells(probe: UploadedFile['probe']) {
  if (!probe) return []
  return [
    ['分辨率', probe.width && probe.height ? `${probe.width} × ${probe.height}` : '—'],
    ['帧率', probe.has_video ? `${Number(probe.fps.toFixed(3))} fps` : '—'],
    ['总帧数', probe.has_video ? `${probe.nb_frames} 帧` : '—'],
    ['时长', `${probe.duration.toFixed(2)} s`],
    ['编码', probe.codec],
    ['容器', probe.container || '—'],
    ['音轨', probe.has_audio ? '有' : '无'],
    ['体积', readableSize(probe.size)],
  ]
}

defineExpose({ addFiles, clear, openPicker })
</script>

<template>
  <div class="fdz" :class="{ 'fdz--compact': compact }">
    <div
      class="fdz__zone"
      :class="{ 'is-dragging': isDragging, 'is-busy': busy, 'is-disabled': disabled }"
      data-dropzone
      role="button"
      tabindex="0"
      :aria-disabled="disabled"
      @click="openPicker"
      @keydown.enter.prevent="openPicker"
      @keydown.space.prevent="openPicker"
      @dragover="onDragOver"
      @dragleave="onDragLeave"
      @drop="onDrop"
    >
      <div class="fdz__icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 16V4m0 0L8 8m4-4 4 4" />
          <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
        </svg>
      </div>
      <div class="fdz__title">{{ title }}</div>
      <div class="fdz__sub">{{ subtitle }}</div>
      <div class="fdz__ops" @click.stop>
        <button type="button" class="fdz__chip" :disabled="disabled" @click="openPicker">选择文件</button>
        <button
          v-if="directory"
          type="button"
          class="fdz__chip"
          :disabled="disabled"
          @click="openDirPicker"
        >
          选择文件夹
        </button>
        <span v-if="busy" class="fdz__busy">上传中…</span>
      </div>

      <input
        ref="fileInput"
        class="fdz__input"
        type="file"
        :accept="accept || undefined"
        :multiple="multiple"
        @change="onInputChange"
      />
      <input
        v-if="directory"
        ref="dirInput"
        class="fdz__input"
        type="file"
        webkitdirectory
        :accept="accept || undefined"
        multiple
        @change="onInputChange"
      />
    </div>

    <div v-if="queue.length" class="fdz__queue">
      <div v-for="q in queue" :key="q.key" class="fdz__queue-item" :class="`is-${q.status}`">
        <div class="fdz__queue-head">
          <span class="ellipsis">{{ q.name }}</span>
          <span class="text-xs text-muted">
            {{ q.status === 'error' ? q.error : `${Math.round(q.ratio * 100)}% · ${readableSize(q.size)}` }}
          </span>
        </div>
        <div class="fdz__bar"><i :style="{ width: `${q.ratio * 100}%` }" /></div>
      </div>
    </div>

    <div v-if="showProbe && items.length" class="fdz__probes">
      <div v-for="item in items" :key="item.upload_id || item.name" class="fdz__probe">
        <div class="fdz__probe-head">
          <strong class="ellipsis" :title="item.name">{{ item.name }}</strong>
          <span class="text-xs text-muted">{{ readableSize(item.size) }}</span>
        </div>
        <div v-if="item.probe" class="fdz__probe-grid">
          <div v-for="[label, value] in probeCells(item.probe)" :key="label" class="fdz__probe-cell">
            <label>{{ label }}</label>
            <b>{{ value }}</b>
          </div>
        </div>
        <div v-else class="fdz__probe-error">
          {{ item.probe_error || '该文件无法解析媒体信息' }}
          <template v-if="!item.supported"> · 类型不受支持，将不会导入素材库</template>
        </div>
      </div>
    </div>

    <div v-if="showList && items.length" class="fdz__list">
      <div class="fdz__list-head">
        <span>已就绪 {{ items.length }} 个文件</span>
        <button type="button" class="fdz__text-btn" @click="clear">清空</button>
      </div>
      <div class="fdz__list-body wt-scroll">
        <div v-for="(item, index) in items" :key="item.upload_id || item.name" class="fdz__list-item">
          <span class="fdz__dot" :class="{ 'is-bad': !item.supported }" />
          <span class="ellipsis fdz__list-name" :title="item.name">{{ item.name }}</span>
          <span class="text-xs text-muted">
            {{ item.probe?.width ? `${item.probe.width}×${item.probe.height} · ` : '' }}{{ readableSize(item.size) }}
          </span>
          <button type="button" class="fdz__remove" title="移除" @click="remove(index)">×</button>
        </div>
      </div>
      <p v-if="!hideStorageHint" class="fdz__hint">
        文件暂存在本机 D 盘工作区，确认导入后归档进素材库；全程不上传云端。
      </p>
    </div>
  </div>
</template>

<style scoped>
.fdz {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.fdz__zone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 168px;
  padding: var(--sp-5);
  border: 1.5px dashed var(--border-strong);
  border-radius: var(--r-lg);
  background: transparent;
  text-align: center;
  cursor: pointer;
  transition: border-color var(--dur-fast), background var(--dur-fast), transform var(--dur-fast);
}

.fdz--compact .fdz__zone {
  min-height: 116px;
  padding: var(--sp-3);
}

.fdz__zone:hover,
.fdz__zone.is-dragging {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
  transform: translateY(-1px);
}

.fdz__zone.is-disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.fdz__icon {
  display: grid;
  place-items: center;
  color: var(--brand-primary);
}

.fdz__title {
  font-size: 14px;
  font-weight: 650;
  color: var(--text-primary);
}

.fdz__sub {
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.fdz__ops {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: 4px;
  flex-wrap: wrap;
  justify-content: center;
}

.fdz__chip {
  padding: 4px 12px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-full);
  background: var(--bg-surface-2);
  color: var(--text-secondary);
  font-size: 11.5px;
  font-family: inherit;
  cursor: pointer;
  transition: all var(--dur-fast);
}

.fdz__chip:hover {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
}

.fdz__busy {
  font-size: 11px;
  color: var(--brand-primary);
}

.fdz__input {
  display: none;
}

.fdz__queue,
.fdz__probes,
.fdz__list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.fdz__queue-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 11.5px;
  color: var(--text-secondary);
}

.fdz__queue-head {
  display: flex;
  justify-content: space-between;
  gap: var(--sp-3);
}

.fdz__bar {
  height: 4px;
  overflow: hidden;
  border-radius: var(--r-full);
  background: var(--bg-fill);
}

.fdz__bar i {
  display: block;
  height: 100%;
  border-radius: inherit;
  background: var(--brand-primary);
  transition: width 0.18s ease-out;
}

.fdz__queue-item.is-error .fdz__bar i {
  background: var(--accent-red, #e05a5a);
}

.fdz__probe {
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  padding: var(--sp-3) var(--sp-4);
  background: var(--bg-surface-2);
}

.fdz__probe-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  margin-bottom: var(--sp-2);
  font-size: 12.5px;
  color: var(--text-primary);
}

.fdz__probe-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: var(--sp-2);
}

.fdz__probe-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.fdz__probe-cell label {
  font-size: 10px;
  color: var(--text-secondary);
}

.fdz__probe-cell b {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-primary);
}

.fdz__probe-error {
  font-size: 11.5px;
  color: var(--accent-amber);
}

.fdz__list-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 11.5px;
  color: var(--text-secondary);
}

.fdz__text-btn {
  border: 0;
  background: none;
  color: var(--brand-primary);
  font-size: 11.5px;
  font-family: inherit;
  cursor: pointer;
}

.fdz__list-body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  max-height: 168px;
  overflow-y: auto;
}

.fdz__list-item {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  padding: 5px 2px;
  border-bottom: 1px dashed var(--border-light);
  font-size: 11.5px;
  color: var(--text-secondary);
}

.fdz__dot {
  width: 6px;
  height: 6px;
  flex-shrink: 0;
  border-radius: 50%;
  background: var(--brand-primary);
}

.fdz__dot.is-bad {
  background: var(--accent-amber);
}

.fdz__list-name {
  flex: 1;
  min-width: 0;
}

.fdz__remove {
  border: 0;
  background: none;
  color: var(--text-muted);
  font-size: 15px;
  line-height: 1;
  cursor: pointer;
}

.fdz__remove:hover {
  color: var(--accent-red, #e05a5a);
}

.fdz__hint {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-secondary);
}
</style>
