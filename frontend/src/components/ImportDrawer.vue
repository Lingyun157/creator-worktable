<script setup lang="ts">
/**
 * 全站统一「添加素材」抽屉（挂在 App.vue，任意页面拖入文件都会打开）
 *
 * 主通道借鉴 Frame Studio：拖入文件 / 文件夹 或点击选择 → 流式上传 + 实时进度
 * → 落盘即 ffprobe 探测 → 确认后归档进素材库。浏览器拿不到绝对路径也能导入。
 * 保留「扫描本机目录」作为批量导入已有目录的次要通道。
 */
import { computed, nextTick, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { materialApi, systemApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useImportStore, useLibraryStore, useTaskStore } from '@/stores'
import TagSelect from './TagSelect.vue'
import EmptyState from './EmptyState.vue'
import FileDropZone from './FileDropZone.vue'
import { MEDIA_TYPE_LABELS } from '@/types/common'
import type { ImportMode, ScanDirItem, ScanDirResult } from '@/types'
import type { UploadedFile } from '@/utils/upload'
import { cleanupUploads } from '@/utils/upload'
import { formatBytes, formatDuration } from '@/utils/format'
import { resolveDroppedPath } from '@/utils'

const props = defineProps<{ modelValue: boolean }>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'imported', taskIds: string[]): void
}>()

const libraryStore = useLibraryStore()
const taskStore = useTaskStore()
const importStore = useImportStore()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

type ImportChannel = 'upload' | 'scan'

const channel = ref<ImportChannel>('upload')
const dropzone = ref<InstanceType<typeof FileDropZone> | null>(null)
const uploaded = ref<UploadedFile[]>([])

const scanning = ref(false)
const importing = ref(false)
const picking = ref(false)
const isDragging = ref(false)
const scanResult = ref<ScanDirResult | null>(null)
const checkedPaths = ref<string[]>([])

const form = ref({
  path: '',
  recursive: true,
  mode: 'copy' as ImportMode,
  category_id: null as number | null,
  tags: [] as string[],
  skip_duplicate: true,
})

const importable = computed(() => (scanResult.value?.items ?? []).filter((i) => i.supported))
const unsupportedItems = computed(() => (scanResult.value?.items ?? []).filter((i) => !i.supported))
const importableSize = computed(() =>
  importable.value.filter((i) => checkedPaths.value.includes(i.path)).reduce((s, i) => s + i.size, 0),
)
const allChecked = computed(
  () => importable.value.length > 0 && checkedPaths.value.length === importable.value.length,
)
const indeterminate = computed(
  () => checkedPaths.value.length > 0 && checkedPaths.value.length < importable.value.length,
)

const uploadReady = computed(() =>
  uploaded.value.filter((f) => f.supported && Boolean(f.upload_id)),
)
const selectedCount = computed(() =>
  channel.value === 'upload' ? uploadReady.value.length : checkedPaths.value.length,
)
const canSubmit = computed(() => selectedCount.value > 0 && !importing.value)

const modeOptions = computed(() =>
  channel.value === 'upload'
    ? [
        { value: 'copy', label: '归档到素材库', hint: '保留暂存副本直到导入完成' },
        { value: 'move', label: '移动到素材库', hint: '不额外占用磁盘空间' },
      ]
    : [
        { value: 'copy', label: '复制到素材库', hint: '保留原文件，适合归档' },
        { value: 'move', label: '移动到素材库', hint: '原位置文件将被移动' },
        { value: 'reference', label: '仅登记不搬运', hint: '文件保留原位置，仅登记路径' },
      ],
)

const categoryOptions = computed(() => libraryStore.categoryOptions)
const step = computed(() => (selectedCount.value > 0 ? 2 : 1))

/* ---------------- 目录扫描通道 ---------------- */

async function pickDir() {
  picking.value = true
  try {
    const res = await systemApi.pickPath('directory', form.value.path || undefined)
    if (!res.canceled && res.paths?.[0]) form.value.path = res.paths[0]
  } finally {
    picking.value = false
  }
}

async function pickFiles() {
  picking.value = true
  try {
    const res = await systemApi.pickPath('files', form.value.path || undefined)
    if (!res.canceled && res.paths?.length) {
      if (res.paths.length > 1) {
        ElMessage({ message: `已选择 ${res.paths.length} 个文件，将扫描首个文件所在目录`, type: 'info' })
      }
      form.value.path = res.paths[0]
    }
  } finally {
    picking.value = false
  }
}

function handleDragOver(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = true
}

function handleDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false
}

function handleDrop(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false
  const found = resolveDroppedPath(e)
  if (found) {
    form.value.path = found
    return
  }
  ElMessage({ message: '浏览器限制无法直接读取路径，已为你打开系统选择框', type: 'info' })
  void pickDir()
}

async function scan() {
  const path = form.value.path.trim()
  if (!path) {
    ElMessage({ message: '请输入要扫描的目录或文件绝对路径', type: 'warning' })
    return
  }
  scanning.value = true
  try {
    const res = await materialApi.scanDir({ path, recursive: form.value.recursive })
    scanResult.value = res
    checkedPaths.value = (res.items ?? [])
      .filter((i) => i.supported && !i.is_duplicate)
      .map((i) => i.path)
  } catch {
    scanResult.value = null
  } finally {
    scanning.value = false
  }
}

function toggleAll(checked: boolean) {
  checkedPaths.value = checked ? importable.value.map((i) => i.path) : []
}

function toggleOne(item: ScanDirItem, checked: boolean) {
  const set = new Set(checkedPaths.value)
  if (checked) set.add(item.path)
  else set.delete(item.path)
  checkedPaths.value = Array.from(set)
}

/* ---------------- 提交 ---------------- */

async function submitImport() {
  if (!canSubmit.value) {
    ElMessage({ message: '请先拖入或选择要导入的文件', type: 'warning' })
    return
  }
  importing.value = true
  try {
    let taskIds: string[] = []
    if (channel.value === 'upload') {
      const res = await materialApi.importUploads({
        upload_ids: uploadReady.value.map((f) => f.upload_id),
        mode: form.value.mode === 'move' ? 'move' : 'copy',
        category_id: form.value.category_id,
        tags: form.value.tags,
        skip_duplicate: form.value.skip_duplicate,
      })
      taskIds = res.task_ids ?? []
      notifySuccess(res.message || '已提交后台导入任务')
    } else {
      const res = await materialApi.import({
        paths: checkedPaths.value,
        recursive: form.value.recursive,
        mode: form.value.mode,
        category_id: form.value.category_id,
        tags: form.value.tags,
        skip_duplicate: form.value.skip_duplicate,
      })
      taskIds = res.task_ids ?? []
      notifySuccess(res.message || '已提交后台导入任务')
    }
    taskStore.subscribe(taskIds)
    importStore.notifyImported()
    emit('imported', taskIds)
    reset()
    visible.value = false
  } finally {
    importing.value = false
  }
}

async function cleanStaging() {
  try {
    const res = await cleanupUploads(0)
    ElMessage({ message: `已清理 ${res.removed} 个暂存文件，释放 ${res.freed}`, type: 'success' })
  } catch (e) {
    ElMessage({ message: (e as Error).message || '清理失败', type: 'error' })
  }
}

function reset() {
  uploaded.value = []
  scanResult.value = null
  checkedPaths.value = []
  form.value.path = ''
  dropzone.value?.clear()
}

function switchChannel(next: ImportChannel) {
  channel.value = next
  if (next === 'upload' && form.value.mode === 'reference') form.value.mode = 'copy'
}

// 打开抽屉：载入分类，并把全局拖放层送来的 File 交给统一上传区
watch(visible, async (open) => {
  if (!open) return
  if (libraryStore.categories.length === 0) void libraryStore.loadCategories(true)
  const pending = importStore.takePending()
  if (pending.length) {
    channel.value = 'upload'
    await nextTick()
    await nextTick()
    void dropzone.value?.addFiles(pending)
  }
})
</script>

<template>
  <el-drawer v-model="visible" title="添加素材" size="840px" destroy-on-close>
    <div class="import-drawer">
      <div class="import-steps">
        <div class="import-steps__item" :class="{ 'is-active': step === 1, 'is-done': step > 1 }">
          <b>1</b><span>选择文件</span>
        </div>
        <div class="import-steps__line" />
        <div class="import-steps__item" :class="{ 'is-active': step === 2 }">
          <b>2</b><span>确认与设置</span>
        </div>
        <div class="import-steps__line" />
        <div class="import-steps__item"><b>3</b><span>归档入库</span></div>
      </div>

      <el-tabs v-model="channel" class="import-tabs" @tab-change="(v: string | number) => switchChannel(String(v) as ImportChannel)">
        <el-tab-pane label="拖入文件（推荐）" name="upload">
          <div class="import-tab-body">
            <FileDropZone
              ref="dropzone"
              v-model="uploaded"
              title="拖拽文件或整个文件夹到这里，或点击选择"
              subtitle="支持视频 / 音频 / 图片；上传后自动解析分辨率、帧率、时长与编码"
              accept="video/*,audio/*,image/*,.mkv,.mov,.webm,.flv,.m4v,.webp,.apng"
              :max-files="200"
              :max-size-mb="4096"
              :delete-remote="false"
            />
            <div class="import-inline-ops">
              <span class="text-xs text-muted">已就绪 {{ uploadReady.length }} 个可导入文件</span>
              <button type="button" class="import-link" @click="cleanStaging">清理暂存区</button>
            </div>
          </div>
        </el-tab-pane>

        <el-tab-pane label="扫描本机目录" name="scan">
          <div class="import-tab-body">
            <div
              class="path-picker"
              data-dropzone
              :class="{ 'is-dragging': isDragging }"
              @dragover="handleDragOver"
              @dragleave="handleDragLeave"
              @drop="handleDrop"
            >
              <el-input
                v-model="form.path"
                placeholder="拖拽文件夹到此处，或点击右侧按钮浏览"
                clearable
                @keyup.enter="scan"
              />
              <el-button :loading="picking" @click="pickDir" title="选择目录">目录</el-button>
              <el-button :loading="picking" @click="pickFiles" title="选择文件">文件</el-button>
            </div>
            <p class="path-picker__hint">适合批量导入已经在电脑里的整个素材目录，不需要重新上传</p>

            <div class="import-step__row">
              <el-checkbox v-model="form.recursive">递归扫描子目录</el-checkbox>
              <el-button type="primary" :loading="scanning" @click="scan">开始扫描</el-button>
            </div>

            <template v-if="scanResult">
              <div class="import-toolbar">
                <el-checkbox
                  :model-value="allChecked"
                  :indeterminate="indeterminate"
                  @change="(v: boolean | string | number) => toggleAll(Boolean(v))"
                >
                  全选可导入项（{{ importable.length }}）
                </el-checkbox>
                <span class="text-xs text-muted">
                  已选 {{ checkedPaths.length }} 个 · {{ formatBytes(importableSize) }}
                </span>
              </div>

              <EmptyState
                v-if="importable.length === 0"
                size="small"
                title="没有可导入的文件"
                description="该目录下没有受支持的视频 / 音频 / 图片文件"
              />
              <div v-else class="import-list wt-scroll">
                <label
                  v-for="item in importable"
                  :key="item.path"
                  class="import-item"
                  :class="{ 'is-checked': checkedPaths.includes(item.path) }"
                >
                  <el-checkbox
                    :model-value="checkedPaths.includes(item.path)"
                    @change="(v: boolean | string | number) => toggleOne(item, Boolean(v))"
                  />
                  <div class="import-item__main">
                    <div class="import-item__name ellipsis" :title="item.path">{{ item.name }}</div>
                    <div class="import-item__meta">
                      <span>{{ MEDIA_TYPE_LABELS[item.media_type] ?? item.media_type }}</span>
                      <span>{{ formatBytes(item.size) }}</span>
                      <span v-if="item.duration">{{ formatDuration(item.duration) }}</span>
                    </div>
                  </div>
                  <el-tag v-if="item.is_duplicate" size="small" type="warning" effect="light">疑似重复</el-tag>
                </label>
              </div>

              <el-collapse v-if="unsupportedItems.length" class="mt-3">
                <el-collapse-item :title="`不支持的文件（${unsupportedItems.length}）`">
                  <div class="unsupported-list">
                    <div v-for="u in unsupportedItems" :key="u.path" class="text-xs text-muted">
                      {{ u.name }} <span class="mono">{{ u.ext }}</span>
                    </div>
                  </div>
                </el-collapse-item>
              </el-collapse>
            </template>
          </div>
        </el-tab-pane>
      </el-tabs>

      <section class="import-step">
        <div class="import-step__head">
          <span class="import-step__index">2</span>
          <div>
            <h4>导入设置</h4>
            <p>导入过程需读取媒体元数据与指纹，将在后台任务中执行</p>
          </div>
        </div>

        <div class="import-step__body">
          <div class="import-field">
            <label>导入方式</label>
            <el-radio-group v-model="form.mode">
              <el-radio v-for="m in modeOptions" :key="m.value" :value="m.value">
                {{ m.label }}
                <span class="text-xs text-muted">（{{ m.hint }}）</span>
              </el-radio>
            </el-radio-group>
          </div>

          <div class="import-field">
            <label>目标分类</label>
            <el-select
              v-model="form.category_id"
              clearable
              filterable
              placeholder="留空则使用「自用素材」"
              style="width: 100%"
            >
              <el-option
                v-for="opt in categoryOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </div>

          <div class="import-field">
            <label>统一附加标签</label>
            <TagSelect v-model="form.tags" placeholder="选择或输入标签" />
          </div>

          <el-checkbox v-model="form.skip_duplicate">命中同指纹素材时跳过（推荐）</el-checkbox>
        </div>
      </section>
    </div>

    <template #footer>
      <div class="import-footer">
        <el-button text @click="reset">清空选择</el-button>
        <div class="flex gap-2">
          <el-button @click="visible = false">取消</el-button>
          <el-button type="primary" :disabled="!canSubmit" :loading="importing" @click="submitImport">
            导入 {{ selectedCount }} 个文件
          </el-button>
        </div>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped src="./ImportDrawer.css"></style>
<style scoped>
.import-steps {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-bottom: var(--sp-5);
  font-size: 11.5px;
  color: var(--text-muted);
}

.import-steps__item {
  display: flex;
  align-items: center;
  gap: 6px;
  white-space: nowrap;
}

.import-steps__item b {
  display: grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border: 1px solid var(--border-base);
  border-radius: 50%;
  font-size: 10px;
  font-weight: 700;
}

.import-steps__item.is-active {
  color: var(--brand-primary);
}

.import-steps__item.is-active b {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}

.import-steps__item.is-done b {
  border-color: var(--brand-primary);
  color: var(--brand-primary);
}

.import-steps__line {
  flex: 1;
  height: 1px;
  background: var(--border-light);
}

.import-tabs {
  margin-bottom: var(--sp-4);
}

.import-tab-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  padding-top: var(--sp-2);
}

.import-inline-ops {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.import-link {
  border: 0;
  background: none;
  padding: 0;
  color: var(--brand-primary);
  font-size: 11.5px;
  font-family: inherit;
  cursor: pointer;
}
</style>
