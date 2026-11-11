<script setup lang="ts">
/**
 * 下载记录表格（API.md 第七章）
 *
 * 负责：列表查询与分页 / 表格渲染 / 行操作 / 空态与错误态降级。
 * 筛选栏见 RecordsFilterBar.vue，批量操作条见 RecordsBatchBar.vue，
 * 行操作见 useRecordActions.ts。
 * 记录列表接口：GET /downloads。
 */
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { downloadApi } from '@/api'
import { notifyWarning } from '@/api/http'
import EmptyState from '@/components/EmptyState.vue'
import TaskProgress from '@/components/TaskProgress.vue'
import RecordsBatchBar from './RecordsBatchBar.vue'
import RecordsFilterBar from './RecordsFilterBar.vue'
import RecordsRowActions from './RecordsRowActions.vue'
import RecordsStatusCell from './RecordsStatusCell.vue'
import { useRecordActions } from './useRecordActions'
import { formatBytes, formatCostTime, formatDateTime } from '@/utils/format'
import {
  MEDIA_TYPE_LABELS,
  PLATFORM_LABELS,
  QUALITY_LABELS,
  type DownloadListQuery,
  type DownloadRecord,
  type MediaType,
  type Platform,
  type QualityCode,
  type SortOrder,
  type TaskStatus,
} from '@/types'

const emit = defineEmits<{
  /** 数据发生变化（删除 / 重试 / 入库），父级据此刷新统计 */
  (e: 'mutated'): void
}>()

/* ---------------- 列表状态 ---------------- */
const records = ref<DownloadRecord[]>([])
const loading = ref(false)
const error = ref('')
const total = ref(0)
const page = ref(1)
const pageSize = ref(20)
const selected = ref<DownloadRecord[]>([])
/** 高亮的记录 id（从活跃任务面板跳转过来时） */
const highlightId = ref<number | null>(null)

/* ---------------- 筛选状态 ---------------- */
const keyword = ref('')
const statusFilter = ref<TaskStatus[]>([])
const platformFilter = ref<Platform | ''>('')
const mediaTypeFilter = ref<MediaType | ''>('')
const dateRange = ref<[string, string] | null>(null)
const sortBy = ref<'created_at' | 'finished_at' | 'file_size' | 'title'>('created_at')
const order = ref<SortOrder>('desc')

const tableRef = ref<{ clearSelection: () => void } | null>(null)
const rootRef = ref<HTMLElement | null>(null)

const hasFilters = computed(
  () =>
    keyword.value.trim().length > 0 ||
    statusFilter.value.length > 0 ||
    platformFilter.value !== '' ||
    mediaTypeFilter.value !== '' ||
    dateRange.value !== null,
)

/* ---------------- 查询 ---------------- */
function buildQuery(): DownloadListQuery {
  const range = dateRange.value
  return {
    page: page.value,
    page_size: pageSize.value,
    keyword: keyword.value.trim() || undefined,
    status: statusFilter.value.length ? [...statusFilter.value] : undefined,
    platform: platformFilter.value || undefined,
    media_type: mediaTypeFilter.value || undefined,
    start_date: range?.[0] || undefined,
    end_date: range?.[1] || undefined,
    sort_by: sortBy.value,
    order: order.value,
  }
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await downloadApi.list(buildQuery())
    records.value = res.items ?? []
    total.value = res.total ?? 0
  } catch (e) {
    error.value = (e as Error).message || '下载记录加载失败'
    records.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

/** 筛选条件变化：回到第 1 页并重新查询 */
function reload() {
  page.value = 1
  selected.value = []
  tableRef.value?.clearSelection()
  void load()
}

/** 恢复默认筛选（不触发请求，由调用方决定何时查询） */
function applyDefaultFilters() {
  keyword.value = ''
  statusFilter.value = []
  platformFilter.value = ''
  mediaTypeFilter.value = ''
  dateRange.value = null
  sortBy.value = 'created_at'
  order.value = 'desc'
  selected.value = []
  tableRef.value?.clearSelection()
}

function resetFilters() {
  const onFirstPage = page.value === 1
  applyDefaultFilters()
  page.value = 1
  // page 变化时由 watch 触发查询，避免重复请求
  if (onFirstPage) void load()
}

watch(page, () => {
  selected.value = []
  tableRef.value?.clearSelection()
  void load()
})

watch(pageSize, () => reload())

/* ---------------- 展示映射 ---------------- */
function platformLabel(p: Platform): string {
  return PLATFORM_LABELS[p] ?? p
}

function mediaLabel(m: MediaType): string {
  return MEDIA_TYPE_LABELS[m] ?? m
}

function qualityLabel(q: QualityCode | null): string {
  if (!q) return '—'
  return QUALITY_LABELS[q] ?? q
}

/** 清晰度权重，用于比较「实际落地」与「请求」的档位高低 */
const QUALITY_RANK: Record<string, number> = {
  original: 100,
  '4k': 90,
  '1080p': 80,
  '720p': 70,
  '480p': 60,
  '360p': 50,
  audio_only: 10,
}

/**
 * 实际落地档位**低于**请求档位才算画质降级（API.md 4.4）。
 *
 * - 「原画质」语义是「平台最高可用」，本身不构成降级基准，故不参与判定；
 * - 用权重比较而非字符串不等，避免同档位内的差异（如 1080P60 拿到 1080P）被误报。
 */
function isDowngraded(record: DownloadRecord): boolean {
  const requested = record.requested_quality
  if (!requested || !record.quality || requested === 'original') return false
  const reqRank = QUALITY_RANK[requested]
  const actRank = QUALITY_RANK[record.quality]
  if (reqRank == null || actRank == null) return requested !== record.quality
  return actRank < reqRank
}

function rowClassName({ row }: { row: DownloadRecord }): string {
  return row.id === highlightId.value ? 'record-row--highlight' : ''
}

function onSelectionChange(rows: DownloadRecord[]) {
  selected.value = rows
}

function clearSelection() {
  selected.value = []
  tableRef.value?.clearSelection()
}

/* ---------------- 行操作 ---------------- */
const { busyId, retryRecord, openFolder, addToLibrary, removeRecord } = useRecordActions({
  records,
  page,
  load,
  onMutated: () => emit('mutated'),
})

/* ---------------- 批量操作 ---------------- */
/** 批量操作成功：清空选择并刷新当前页 */
function onBatchDone() {
  clearSelection()
  void load()
  emit('mutated')
}

/* ---------------- 供父组件调用 ---------------- */
/** 定位到某条下载记录（活跃任务面板点击任务时调用） */
async function focusRecord(id: number) {
  if (!records.value.some((r) => r.id === id)) {
    applyDefaultFilters()
    page.value = 1
    await load()
  }
  await nextTick()
  const node = rootRef.value?.querySelector<HTMLElement>(`[data-record-id="${id}"]`)
  if (!node) {
    notifyWarning('该记录不在当前筛选结果中')
    return
  }
  highlightId.value = id
  node.scrollIntoView({ behavior: 'smooth', block: 'center' })
  window.setTimeout(() => {
    if (highlightId.value === id) highlightId.value = null
  }, 2600)
}

defineExpose({
  refresh: () => load(),
  focusRecord,
})

onMounted(() => {
  void load()
})
</script>

<template>
  <section ref="rootRef" class="records-table wt-card">
    <!-- ============ 筛选栏 ============ -->
    <RecordsFilterBar
      v-model:keyword="keyword"
      v-model:statusFilter="statusFilter"
      v-model:platformFilter="platformFilter"
      v-model:mediaTypeFilter="mediaTypeFilter"
      v-model:dateRange="dateRange"
      v-model:sortBy="sortBy"
      v-model:order="order"
      :has-filters="hasFilters"
      @search="reload()"
      @reset="resetFilters()"
    />

    <!-- ============ 批量操作条 ============ -->
    <RecordsBatchBar :rows="selected" @clear="clearSelection()" @done="onBatchDone()" />

    <!-- ============ 表格 ============ -->
    <el-table
      ref="tableRef"
      v-loading="loading"
      class="wt-table"
      :data="records"
      row-key="id"
      stripe
      :row-class-name="rowClassName"
      @selection-change="onSelectionChange"
    >
      <el-table-column type="selection" width="44" />

      <el-table-column label="标题" min-width="220">
        <template #default="{ row }">
          <el-tooltip :content="row.title" placement="top" :show-after="300">
            <div class="cell-title" :data-record-id="row.id">
              <span class="cell-title__text">{{ row.title }}</span>
              <span v-if="row.author" class="cell-title__author">{{ row.author }}</span>
            </div>
          </el-tooltip>
        </template>
      </el-table-column>

      <el-table-column label="平台" width="76">
        <template #default="{ row }">
          <span class="text-secondary">{{ platformLabel(row.platform) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="类型" width="64">
        <template #default="{ row }">
          <span class="text-secondary">{{ mediaLabel(row.media_type) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="清晰度" width="148">
        <template #default="{ row }">
          <div class="cell-quality">
            <span class="cell-quality__value">{{ qualityLabel(row.quality) }}</span>
            <template v-if="isDowngraded(row)">
              <span class="cell-quality__req">
                ← 请求 {{ qualityLabel(row.requested_quality) }}
              </span>
              <el-tooltip
                content="原请求清晰度不可用，服务端已自动降级到最接近的可用档位"
                placement="top"
              >
                <span class="tag-downgrade">已降级</span>
              </el-tooltip>
            </template>
          </div>
        </template>
      </el-table-column>

      <el-table-column label="进度" width="160">
        <template #default="{ row }">
          <TaskProgress
            :task-id="row.task_id"
            :progress="row.progress"
            :status="row.status"
            size="mini"
            :show-meta="false"
          />
        </template>
      </el-table-column>

      <el-table-column label="体积" width="88">
        <template #default="{ row }">
          <span class="mono text-secondary">{{ formatBytes(row.file_size) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="状态" width="104">
        <template #default="{ row }">
          <RecordsStatusCell :row="row" />
        </template>
      </el-table-column>

      <el-table-column label="耗时" width="76">
        <template #default="{ row }">
          <span class="mono text-muted">{{ formatCostTime(row.created_at, row.finished_at) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="创建时间" width="148">
        <template #default="{ row }">
          <span class="text-muted nowrap">{{ formatDateTime(row.created_at) }}</span>
        </template>
      </el-table-column>

      <el-table-column label="操作" width="232" fixed="right">
        <template #default="{ row }">
          <RecordsRowActions
            :row="row"
            :busy-id="busyId"
            @retry="retryRecord"
            @open-folder="openFolder"
            @add-to-library="addToLibrary"
            @remove="removeRecord"
          />
        </template>
      </el-table-column>

      <template #empty>
        <EmptyState
          v-if="error"
          error
          title="下载记录加载失败"
          :description="error"
        >
          <el-button @click="load()">重试</el-button>
        </EmptyState>

        <EmptyState
          v-else-if="hasFilters"
          title="没有符合条件的记录"
          description="当前筛选条件下没有任何下载记录，试试放宽条件"
        >
          <el-button @click="resetFilters()">重置筛选</el-button>
        </EmptyState>

        <EmptyState
          v-else
          title="还没有下载记录"
          description="到「视频下载」页粘贴链接，下载完成后记录会出现在这里"
        />
      </template>
    </el-table>

    <!-- ============ 分页 ============ -->
    <div v-if="total > 0" class="table-footer">
      <span class="text-muted text-sm">
        共 {{ total }} 条{{ selected.length ? ` · 已选 ${selected.length} 条` : '' }}
      </span>
      <el-pagination
        v-model:current-page="page"
        v-model:page-size="pageSize"
        background
        :page-sizes="[20, 50, 100]"
        :total="total"
        layout="sizes, prev, pager, next, jumper"
      />
    </div>
  </section>
</template>

<style scoped src="./RecordsTable.css"></style>
