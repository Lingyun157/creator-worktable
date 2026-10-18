<script setup lang="ts">
/**
 * 本地素材导入抽屉：先预扫描（POST /materials/scan-dir）再提交导入（POST /materials/import）
 * 导入走后台任务，进度由 WebSocket 推送
 */
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { materialApi, systemApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useLibraryStore, useTaskStore } from '@/stores'
import TagSelect from './TagSelect.vue'
import EmptyState from './EmptyState.vue'
import { MEDIA_TYPE_LABELS } from '@/types/common'
import type { ImportMode, ScanDirItem, ScanDirResult } from '@/types'
import { formatBytes, formatDuration } from '@/utils/format'
import { resolveDroppedPath } from '@/utils'

const props = defineProps<{ modelValue: boolean }>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'imported', taskIds: string[]): void
}>()

const libraryStore = useLibraryStore()
const taskStore = useTaskStore()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const step = ref(0)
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

/** 可导入项（supported=true） */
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

async function pickDir() {
  picking.value = true
  try {
    const res = await systemApi.pickPath('directory', form.value.path || undefined)
    if (!res.canceled && res.paths?.[0]) {
      form.value.path = res.paths[0]
    }
  } finally {
    picking.value = false
  }
}

async function pickFiles() {
  picking.value = true
  try {
    const res = await systemApi.pickPath('files', form.value.path || undefined)
    if (!res.canceled && res.paths?.length) {
      // scan-dir 只接受单个路径：多文件时取首文件所在目录，让用户在结果中勾选
      if (res.paths.length > 1) {
        ElMessage({ message: `已选择 ${res.paths.length} 个文件，将扫描首个文件所在目录`, type: 'info' })
      }
      const first = res.paths[0]
      form.value.path = first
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

  // 浏览器安全限制无法读取绝对路径，自动弹出系统选择框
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
    // 默认勾选全部可导入且非重复项
    checkedPaths.value = (res.items ?? [])
      .filter((i) => i.supported && !i.is_duplicate)
      .map((i) => i.path)
    step.value = 1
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

async function submitImport() {
  if (checkedPaths.value.length === 0) {
    ElMessage({ message: '请至少选择一个要导入的文件', type: 'warning' })
    return
  }
  importing.value = true
  try {
    const res = await materialApi.import({
      paths: checkedPaths.value,
      recursive: form.value.recursive,
      mode: form.value.mode,
      category_id: form.value.category_id,
      tags: form.value.tags,
      skip_duplicate: form.value.skip_duplicate,
    })
    taskStore.subscribe(res.task_ids ?? [])
    notifySuccess(res.message || '已提交后台导入任务')
    emit('imported', res.task_ids ?? [])
    reset()
    visible.value = false
  } finally {
    importing.value = false
  }
}

function reset() {
  step.value = 0
  scanResult.value = null
  checkedPaths.value = []
  form.value.path = ''
}

const categoryOptions = computed(() => libraryStore.categoryOptions)

const modeOptions = [
  { value: 'copy', label: '复制到素材库', hint: '保留原文件，适合归档' },
  { value: 'move', label: '移动到素材库', hint: '原位置文件将被移动' },
  { value: 'reference', label: '仅登记不搬运', hint: '文件保留原位置，仅登记路径' },
]

// 打开抽屉时载入分类
watch(visible, (open) => {
  if (open) {
    if (libraryStore.categories.length === 0) void libraryStore.loadCategories(true)
  }
})
</script>

<template>
  <el-drawer v-model="visible" title="导入本地素材" size="760px" destroy-on-close>
    <div class="import-drawer">
      <!-- 步骤 1：扫描 -->
      <section class="import-step" :class="{ 'is-done': step >= 1 }">
        <div class="import-step__head">
          <span class="import-step__index">1</span>
          <div>
            <h4>选择目录并预扫描</h4>
            <p>预扫描不会写入数据库，仅列出可导入项供你确认</p>
          </div>
        </div>

        <div class="import-step__body">
          <div
            class="path-picker"
            :class="{ 'is-dragging': isDragging }"
            @dragover="handleDragOver"
            @dragleave="handleDragLeave"
            @drop="handleDrop"
          >
            <el-input
              v-model="form.path"
              placeholder="拖拽文件/文件夹到此处，或点击右侧按钮浏览"
              clearable
              @keyup.enter="scan"
            >
              <template #prefix><el-icon><FolderOpened /></el-icon></template>
            </el-input>
            <el-button :loading="picking" @click="pickDir" title="选择目录">
              <el-icon><FolderOpened /></el-icon>
              <span class="hide-xs">目录</span>
            </el-button>
            <el-button :loading="picking" @click="pickFiles" title="选择文件">
              <el-icon><Document /></el-icon>
              <span class="hide-xs">文件</span>
            </el-button>
          </div>
          <p class="path-picker__hint">
            支持拖拽文件或文件夹到此输入框；若浏览器限制无法读取路径，会自动弹出系统选择框
          </p>

          <div class="import-step__row">
            <el-checkbox v-model="form.recursive">递归扫描子目录</el-checkbox>
            <el-button type="primary" :loading="scanning" @click="scan">
              <el-icon><Search /></el-icon>开始扫描
            </el-button>
          </div>
        </div>
      </section>

      <!-- 步骤 2：选择文件 -->
      <section v-if="scanResult" class="import-step">
        <div class="import-step__head">
          <span class="import-step__index">2</span>
          <div>
            <h4>确认要导入的文件</h4>
            <p>
              共 {{ scanResult.total_files }} 个文件，支持
              {{ scanResult.supported }} 个，不支持 {{ scanResult.unsupported }} 个，
              合计 {{ formatBytes(scanResult.total_size) }}
              <template v-if="scanResult.duplicated">
                ，命中重复 {{ scanResult.duplicated }} 个
              </template>
            </p>
          </div>
        </div>

        <div class="import-step__body">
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
            icon="WarningFilled"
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
              <el-tag v-if="item.is_duplicate" size="small" type="warning" effect="light">
                疑似重复
              </el-tag>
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
        </div>
      </section>

      <!-- 步骤 3：导入设置 -->
      <section v-if="scanResult" class="import-step">
        <div class="import-step__head">
          <span class="import-step__index">3</span>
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

          <el-checkbox v-model="form.skip_duplicate">
            命中同指纹素材时跳过（推荐）
          </el-checkbox>
        </div>
      </section>
    </div>

    <template #footer>
      <div class="import-footer">
        <el-button v-if="scanResult" text @click="reset">重新扫描</el-button>
        <div class="flex gap-2">
          <el-button @click="visible = false">取消</el-button>
          <el-button
            type="primary"
            :disabled="checkedPaths.length === 0"
            :loading="importing"
            @click="submitImport"
          >
            导入 {{ checkedPaths.length }} 个文件
          </el-button>
        </div>
      </div>
    </template>
  </el-drawer>
</template>

<style scoped src="./ImportDrawer.css"></style>
