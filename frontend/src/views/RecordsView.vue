<script setup lang="ts">
/**
 * 下载记录页（PRD 3.1.2）
 *
 * 结构：状态统计卡片 + 平台分布 + 活跃任务实时面板 + 下载记录表格。
 * 接口：GET /downloads/summary、GET /downloads、GET /tasks?active_only=true、
 *       POST /tasks/clear-finished（API.md 7.3 / 7.10 / 8.1 / 8.5）。
 */
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ElMessageBox } from 'element-plus'
import { downloadApi, taskApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useTaskStore } from '@/stores'
import PageHeader from '@/components/PageHeader.vue'
import CountUp from '@/components/CountUp.vue'
import EmptyState from '@/components/EmptyState.vue'
import ActiveTaskPanel from '@/components/records/ActiveTaskPanel.vue'
import RecordsTable from '@/components/records/RecordsTable.vue'
import { debounce } from '@/utils'
import { formatBytes, formatNumber, formatPercent } from '@/utils/format'
import { PLATFORM_LABELS, type DownloadSummary, type Platform } from '@/types'

/** 子组件通过 defineExpose 暴露的能力 */
interface RecordsTableExpose {
  refresh: () => Promise<void>
  focusRecord: (id: number) => Promise<void>
}

const taskStore = useTaskStore()
const tableRef = ref<RecordsTableExpose | null>(null)

const summary = ref<DownloadSummary | null>(null)
const loadingSummary = ref(true)
const summaryError = ref('')

/** 清理历史任务的"保留天数"，留空表示不限时间 */
const olderDays = ref<number | undefined>(undefined)
const clearing = ref(false)

const activeCount = computed(() => taskStore.activeTasks.length)

/** 统计带：左侧 hero 大数字 + 右侧四格分隔指标 */
const statCards = computed(() => {
  const s = summary.value
  return [
    {
      label: '成功下载',
      value: s ? formatNumber(s.success) : '—',
      sub: s ? `成功率 ${formatPercent(s.success_rate)}` : '',
    },
    {
      label: '失败',
      value: s ? formatNumber(s.failed) : '—',
      sub: s ? `已取消 ${formatNumber(s.canceled)}` : '',
    },
    {
      label: '进行中',
      value: s ? formatNumber(s.running) : '—',
      sub: `活跃任务 ${activeCount.value} 个 · 含排队与暂停`,
    },    {
      label: '累计体积',
      value: s ? formatBytes(s.total_size, 2) : '—',
      sub: s ? '已下载文件合计' : '',
    },
  ]
})

/** 平台分布条形图数据 */
const platformBars = computed(() => {
  const entries = Object.entries(summary.value?.by_platform ?? {})
  const max = Math.max(1, ...entries.map(([, count]) => count))
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([code, count]) => ({
      code,
      name: PLATFORM_LABELS[code as Platform] ?? code,
      count,
      percent: Math.round((count / max) * 100),
    }))
})

async function loadSummary() {
  loadingSummary.value = true
  try {
    summary.value = await downloadApi.summary()
    summaryError.value = ''
  } catch (e) {
    summaryError.value = (e as Error).message || '统计信息加载失败'
  } finally {
    loadingSummary.value = false
  }
}

/** 任务进入终态或数据变化后：刷新列表与统计（防抖，避免频繁请求） */
const refreshAll = debounce(() => {
  void tableRef.value?.refresh()
  void loadSummary()
}, 800)

function onTaskLocate(refId: number) {
  void tableRef.value?.focusRecord(refId)
}

function onMutated() {
  void loadSummary()
}

/** 清理终态任务记录（必须先确认，API.md 8.5） */
async function clearFinished() {
  const days = olderDays.value ?? null
  const scopeText =
    days === null
      ? '将清理全部「已完成 / 已取消」的任务记录（不限时间）'
      : `将清理 ${days} 天前「已完成 / 已取消」的任务记录`
  try {
    await ElMessageBox.confirm(
      `${scopeText}，该操作不可恢复。下载记录与本地文件不受影响。`,
      '清理历史任务',
      { type: 'warning', confirmButtonText: '确定清理', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  clearing.value = true
  try {
    const res = await taskApi.clearFinished({
      statuses: ['success', 'canceled'],
      older_than_days: days,
    })
    notifySuccess(`已清理 ${res.deleted_count} 条历史任务`)
    void tableRef.value?.refresh()
    void loadSummary()
  } finally {
    clearing.value = false
  }
}

function onManualRefresh() {
  void tableRef.value?.refresh()
  void loadSummary()
}

watch(
  () => taskStore.terminalRevision,
  () => {
    // 任务到达终态：自动刷新当前页记录与统计
    refreshAll()
  },
)

onMounted(() => {
  void loadSummary()
})

onUnmounted(() => {
  refreshAll.cancel()
})
</script>

<template>
  <div class="records-view">
    <PageHeader
      eyebrow="05 — TIMELINE"
      title="下载记录"
      description="查看全部下载任务的状态统计与历史记录，进行中的任务会实时刷新进度。"
    >
      <template #actions>
        <el-button @click="onManualRefresh()">
          刷新
        </el-button>

        <el-popover placement="bottom-end" :width="286" trigger="click">
          <template #reference>
            <el-button :loading="clearing">
              清理历史任务
            </el-button>
          </template>

          <div class="clear-pop">
            <p class="clear-pop__desc">清理任务中心的终态任务记录，不影响下载记录与本地文件。</p>
            <div class="clear-pop__row">
              <span>保留最近</span>
              <el-input-number
                v-model="olderDays"
                class="clear-pop__input"
                :min="0"
                :max="3650"
                :controls="false"
                placeholder="不限"
              />
              <span>天</span>
            </div>
            <p class="clear-pop__hint">留空表示不限时间，将清理全部已完成 / 已取消任务。</p>
            <el-button
              type="primary"
              size="small"
              class="w-full"
              :loading="clearing"
              @click="clearFinished()"
            >
              确定清理
            </el-button>
          </div>
        </el-popover>
      </template>
    </PageHeader>

    <!-- ============ 状态统计带 ============ -->
    <section class="wt-card wt-stat-band mb-5 wt-reveal" v-reveal>
      <div class="wt-stat-band__lead">
        <span class="wt-stat-band__label">总记录数</span>
        <div class="wt-stat-band__value">
          <CountUp :value="summary?.total ?? 0" :format="formatNumber" />
        </div>
        <p class="wt-stat-band__sub">
          {{ summary ? `成功 ${formatNumber(summary.success)} · 失败 ${formatNumber(summary.failed)}` : '统计数据不可用' }}
        </p>
      </div>
      <div class="wt-stat-band__grid">
        <div v-for="card in statCards" :key="card.label" class="wt-stat">
          <span class="wt-stat__label">{{ card.label }}</span>
          <span class="wt-stat__value">{{ card.value }}</span>
          <span class="wt-stat__sub">{{ card.sub }}</span>
        </div>
      </div>
    </section>

    <el-alert
      v-if="summaryError"
      class="mb-4"
      type="warning"
      :closable="false"
      title="统计数据加载失败"
    >
      <template #default>
        <div class="flex-between gap-3">
          <span class="text-sm text-secondary">{{ summaryError }}</span>
          <el-button size="small" @click="loadSummary()">重试</el-button>
        </div>
      </template>
    </el-alert>

    <!-- ============ 平台分布 ============ -->
    <section class="wt-card platform-card mb-4 wt-reveal wt-reveal--soft" v-reveal>
      <div class="wt-card__header">
        <div class="wt-card__title">
          <span>平台分布</span>
        </div>
        <span class="text-muted text-xs">按下载记录条数</span>
      </div>
      <div class="wt-card__body">
        <EmptyState
          v-if="platformBars.length === 0"
          size="small"
          title="暂无平台数据"
          description="有下载记录后这里会展示各平台占比"
        />
        <div v-else class="platform-list">
          <div v-for="p in platformBars" :key="p.code" class="platform-row">
            <span class="platform-row__name">{{ p.name }}</span>
            <span class="platform-row__bar">
              <span class="platform-row__fill" :style="{ width: `${p.percent}%` }" />
            </span>
            <span class="platform-row__count mono">{{ formatNumber(p.count) }}</span>
          </div>
        </div>
      </div>
    </section>

    <!-- ============ 活跃任务面板 ============ -->
    <ActiveTaskPanel class="mb-4 wt-reveal wt-reveal--soft" v-reveal @locate="onTaskLocate" @changed="onMutated" />

    <!-- ============ 记录表格 ============ -->
    <RecordsTable ref="tableRef" @mutated="onMutated" />
  </div>
</template>

<style scoped>
.platform-list {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.platform-row {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
}

.platform-row__name {
  flex-shrink: 0;
  width: 56px;
  font-size: 13px;
  color: var(--text-secondary);
}

.platform-row__bar {
  position: relative;
  flex: 1;
  height: 8px;
  border-radius: var(--r-full);
  background: var(--bg-sunken);
  overflow: hidden;
}

.platform-row__fill {
  display: block;
  height: 100%;
  border-radius: var(--r-full);
  background: var(--brand-gradient);
  background-size: 200% 200%;
  animation: wt-gradient-pan 9s var(--ease-in-out) infinite alternate;
  transition: width 0.8s var(--ease-out-expo);
}

.platform-row__count {
  flex-shrink: 0;
  width: 52px;
  text-align: right;
  font-size: 12.5px;
  color: var(--text-secondary);
}

.clear-pop__desc {
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-secondary);
}

.clear-pop__row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin: var(--sp-3) 0 var(--sp-2);
  font-size: 13px;
  color: var(--text-secondary);
}

.clear-pop__input {
  width: 96px;
}

.clear-pop__hint {
  margin-bottom: var(--sp-3);
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}
</style>
