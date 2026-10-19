<script setup lang="ts">
/**
 * 素材库（API.md 第九 ~ 十二章）
 * 左侧分类树 + 右侧网格/列表双视图 + 筛选 + 批量操作 + 查重 + 本地导入
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { materialApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useLibraryStore } from '@/stores'
import PageHeader from '@/components/PageHeader.vue'
import MaterialPreviewDialog from '@/components/MaterialPreviewDialog.vue'
import MaterialEditDialog from '@/components/MaterialEditDialog.vue'
import ImportDrawer from '@/components/ImportDrawer.vue'
import DuplicatePanel from '@/components/DuplicatePanel.vue'
import LibraryBrowser from '@/components/library/LibraryBrowser.vue'
import type { EditorTarget, Material, MaterialStatus } from '@/types'

const route = useRoute()
const router = useRouter()
const libraryStore = useLibraryStore()

const activeTab = ref<'materials' | 'dedup'>('materials')
const materials = ref<Material[]>([])
const loading = ref(false)
const loadError = ref(false)
const facets = ref<{ total_size: number } | null>(null)
const selectMode = ref(false)

const previewVisible = ref(false)
const currentMaterial = ref<Material | null>(null)
const editVisible = ref(false)
const importVisible = ref(false)

const dedupRef = ref<InstanceType<typeof DuplicatePanel>>()

/* ---------------- 列表加载 ---------------- */

async function fetchList() {
  if (activeTab.value === 'dedup') return
  loading.value = true
  loadError.value = false
  try {
    const res = await materialApi.list(libraryStore.listQuery)
    materials.value = res.items ?? []
    libraryStore.total = res.total ?? 0
    facets.value = res.facets ? { total_size: res.facets.total_size } : null
  } catch {
    loadError.value = true
    materials.value = []
    libraryStore.total = 0
  } finally {
    loading.value = false
  }
}

async function refreshAll() {
  await Promise.allSettled([
    fetchList(),
    libraryStore.loadCategories(true),
    libraryStore.loadTags(),
  ])
  if (activeTab.value === 'dedup') dedupRef.value?.refresh()
}

onMounted(async () => {
  libraryStore.restoreViewMode()
  applyRouteQuery()
  await Promise.allSettled([libraryStore.loadCategories(), libraryStore.loadTags()])
  await fetchList()
})

/** 处理外部跳转带来的查询参数（如首页提醒的 ?only_duplicate=true、?status=missing） */
function applyRouteQuery() {
  const q = route.query
  if (q.tab === 'dedup') activeTab.value = 'dedup'
  if (q.import === '1') importVisible.value = true
  if (q.only_duplicate === 'true') libraryStore.onlyDuplicate = true
  if (typeof q.status === 'string' && ['ready', 'missing', 'corrupted'].includes(q.status)) {
    libraryStore.statusFilter = q.status as MaterialStatus
  }
  if (typeof q.keyword === 'string') libraryStore.keyword = q.keyword
  if (typeof q.category_id === 'string') {
    const id = Number(q.category_id)
    if (!Number.isNaN(id)) libraryStore.selectedCategoryId = id
  }
}

watch(
  () => route.query,
  () => {
    applyRouteQuery()
    void fetchList()
  },
)

function changeTab(tab: string | number) {
  activeTab.value = tab as 'materials' | 'dedup'
  if (tab === 'dedup') {
    void router.replace({ query: { ...route.query, tab: 'dedup' } })
    dedupRef.value?.refresh()
  } else {
    const next = { ...route.query }
    delete next.tab
    void router.replace({ query: next })
    void fetchList()
  }
}

/* ---------------- 单素材操作 ---------------- */

function openPreview(m: Material) {
  currentMaterial.value = m
  previewVisible.value = true
}

function openEdit(m: Material) {
  currentMaterial.value = m
  previewVisible.value = false
  editVisible.value = true
}

function onSaved() {
  notifySuccess('已更新')
  void refreshAll()
}

/** 删除素材：先确认记录删除，再单独确认是否删除物理文件 */
async function removeMaterial(m: Material) {
  try {
    await ElMessageBox.confirm(
      `确定删除素材「${m.title}」吗？此操作不可恢复。`,
      '删除素材',
      { type: 'warning', confirmButtonText: '继续', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  let deleteFile = false
  try {
    await ElMessageBox.confirm(
      '是否同时删除本地磁盘上的素材文件？',
      '是否删除物理文件',
      {
        type: 'warning',
        confirmButtonText: '同时删除文件',
        cancelButtonText: '仅删除记录',
        distinguishCancelAndClose: true,
      },
    )
    deleteFile = true
  } catch (action) {
    if (action === 'close') return
  }

  const res = await materialApi.remove(m.id, deleteFile)
  notifySuccess(res.file_deleted ? '素材与文件已删除' : '素材记录已删除')
  libraryStore.clearSelection()
  await refreshAll()
}

async function openFolder(m: Material) {
  await materialApi.openFolder(m.id)
  notifySuccess('已打开所在文件夹')
}

async function copyPath(m: Material) {
  const res = await materialApi.copyPath(m.id)
  notifySuccess(`路径已复制：${res.path}`)
}

async function exportToEditor(m: Material, target: EditorTarget) {
  const label = target === 'jianying' ? '剪映' : 'Premiere'
  const res = await materialApi.exportToEditor(m.id, target)
  if (res.fallback) {
    ElMessage({
      message: `已降级处理：${res.draft_path}（未能直接生成 ${label} 工程，已在项目目录创建素材副本）`,
      type: 'warning',
      duration: 5200,
      showClose: true,
    })
  } else {
    notifySuccess(`已导入${label}：${res.draft_path}`)
  }
}

/** 点击卡片标签快速按标签筛选 */
function filterByTag(name: string) {
  const hit = libraryStore.tags.find((t) => t.name === name)
  if (hit) {
    libraryStore.toggleTag(hit.id)
  } else {
    libraryStore.keyword = name
  }
  libraryStore.page = 1
  void fetchList()
}

/* ---------------- 选择与批量 ---------------- */

function onBatchDone() {
  libraryStore.clearSelection()
  void refreshAll()
}

function exitSelectMode() {
  selectMode.value = false
  libraryStore.clearSelection()
}

/** 切换批量管理模式 */
function toggleSelectMode() {
  selectMode.value = !selectMode.value
  if (!selectMode.value) libraryStore.clearSelection()
}

const totalSize = computed(() => facets.value?.total_size ?? 0)

/* ================= 分段控制器滑块：跟随激活项弹簧滑动 ================= */
const segRef = ref<HTMLElement>()
const segPill = reactive({ x: 0, w: 0, ready: false })

function moveSegPill() {
  const seg = segRef.value
  if (!seg) return
  const active = seg.querySelector<HTMLElement>('.seg__item.is-active')
  if (!active) {
    segPill.ready = false
    return
  }
  segPill.x = active.offsetLeft
  segPill.w = active.offsetWidth
  segPill.ready = true
}

watch(activeTab, () => nextTick(moveSegPill))
onMounted(() => {
  nextTick(moveSegPill)
  window.addEventListener('resize', moveSegPill)
})
onBeforeUnmount(() => window.removeEventListener('resize', moveSegPill))
</script>

<template>
  <div class="library">
    <PageHeader
      eyebrow="03 — LIBRARY"
      title="素材库"
      description="统一管理下载与本地导入的视频、音频、图片素材，支持分类、标签、检索、预览与查重。"
    >
      <template #actions>
        <el-button :disabled="selectMode" @click="importVisible = true">
          导入本地素材
        </el-button>
        <el-button :type="selectMode ? 'primary' : 'default'" @click="toggleSelectMode">
          {{ selectMode ? '退出批量' : '批量管理' }}
        </el-button>
        <el-button :loading="loading" @click="refreshAll">
          刷新
        </el-button>
      </template>
    </PageHeader>

    <div class="library__tabs wt-reveal wt-reveal--soft" v-reveal>
      <div class="seg" ref="segRef">
        <span
          class="seg__pill"
          :class="{ 'is-on': segPill.ready }"
          :style="{ '--pill-x': `${segPill.x}px`, '--pill-w': `${segPill.w}px` }"
          aria-hidden="true"
        />
        <button
          type="button"
          class="seg__item"
          :class="{ 'is-active': activeTab === 'materials' }"
          @click="changeTab('materials')"
        >
          素材浏览
        </button>
        <button
          type="button"
          class="seg__item"
          :class="{ 'is-active': activeTab === 'dedup' }"
          @click="changeTab('dedup')"
        >
          重复素材
        </button>
      </div>
    </div>

    <!-- ============ 素材浏览 ============ -->
    <LibraryBrowser
      v-if="activeTab === 'materials'"
      :materials="materials"
      :loading="loading"
      :load-error="loadError"
      :select-mode="selectMode"
      :total-size="totalSize"
      @search="fetchList"
      @preview="openPreview"
      @edit="openEdit"
      @delete="removeMaterial"
      @open-folder="openFolder"
      @copy-path="copyPath"
      @export="exportToEditor"
      @filter-tag="filterByTag"
      @batch-done="onBatchDone"
      @exit-select="exitSelectMode"
      @go-import="importVisible = true"
    />

    <!-- ============ 查重 ============ -->
    <DuplicatePanel v-else ref="dedupRef" @changed="libraryStore.loadCategories(true)" />

    <!-- ============ 弹窗 / 抽屉 ============ -->
    <MaterialPreviewDialog
      v-model="previewVisible"
      :material="currentMaterial"
      @edit="openEdit"
    />
    <MaterialEditDialog
      v-model="editVisible"
      :material="currentMaterial"
      @saved="onSaved"
    />
    <ImportDrawer v-model="importVisible" @imported="refreshAll" />
  </div>
</template>

<style scoped src="./LibraryView.css"></style>
