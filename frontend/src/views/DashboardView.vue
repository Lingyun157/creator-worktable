<script setup lang="ts">
/**
 * 首页 Dashboard（API.md 第十六章）
 * 数据源：GET /stats/dashboard + GET /stats/trend?days=7
 *
 * 构图（独立站式 editorial 布局）：
 * hero 标题 → 指标带（大数字 + 分隔小指标）→ 快速行动磁贴 →
 * 趋势 / 分布图表区 → 磁盘与健康 → 最近动态信息流
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import type { EChartsOption } from 'echarts'
import { statsApi } from '@/api'
import PageHeader from '@/components/PageHeader.vue'
import ChartBox from '@/components/ChartBox.vue'
import CountUp from '@/components/CountUp.vue'
import EmptyState from '@/components/EmptyState.vue'
import DashboardNotices from '@/components/dashboard/DashboardNotices.vue'
import DashboardStorageRow from '@/components/dashboard/DashboardStorageRow.vue'
import RecentTasksCard from '@/components/dashboard/RecentTasksCard.vue'
import RecentMaterialsCard from '@/components/dashboard/RecentMaterialsCard.vue'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { DashboardStats, Platform, TrendResult } from '@/types'
import {
  formatBytes,
  formatBytesLong,
  formatDurationText,
  formatNumber,
  formatPercent,
} from '@/utils/format'

const router = useRouter()

const loading = ref(true)
const error = ref(false)
const stats = ref<DashboardStats | null>(null)
const trend = ref<TrendResult | null>(null)
const trendLoading = ref(false)
const trendDays = ref(7)

async function fetchDashboard() {
  loading.value = true
  error.value = false
  try {
    stats.value = await statsApi.dashboard()
  } catch {
    error.value = true
    stats.value = null
  } finally {
    loading.value = false
  }
}

async function fetchTrend() {
  trendLoading.value = true
  try {
    trend.value = await statsApi.trend(trendDays.value, 'download')
  } catch {
    trend.value = null
  } finally {
    trendLoading.value = false
  }
}

async function refreshAll() {
  await Promise.allSettled([fetchDashboard(), fetchTrend()])
}

watch(trendDays, () => void fetchTrend())

onMounted(() => {
  void refreshAll()
})

/* ---------------- 统计 ---------------- */
const materialSpark = computed(() => {
  const today = stats.value?.materials.today_added ?? 0
  const base = [0.3, 0.45, 0.4, 0.6, 0.75, 0.65]
  return [...base, Math.min(1, Math.max(0.12, today / 20 + 0.5))]
})

/* ---------------- 图表 ---------------- */

/** 平台分布（饼图） */
const platformOption = computed<EChartsOption | null>(() => {
  const data = stats.value?.by_platform ?? []
  if (data.length === 0) return null
  return {
    animationDuration: 900,
    animationEasing: 'cubicOut',
    tooltip: {
      trigger: 'item',
      formatter: (params: unknown) => {
        const p = params as { name: string; value: number; percent: number }
        return `${p.name}<br/>${formatNumber(p.value)} 个 · ${p.percent}%`
      },
    },
    legend: { bottom: 0, icon: 'circle', itemWidth: 8, itemHeight: 8 },
    series: [
      {
        type: 'pie',
        radius: ['52%', '74%'],
        center: ['50%', '44%'],
        avoidLabelOverlap: true,
        itemStyle: { borderRadius: 6, borderWidth: 2, borderColor: 'transparent' },
        label: { show: false },
        emphasis: { label: { show: true, fontSize: 14, fontWeight: 600, formatter: '{b}\n{d}%' } },
        data: data.map((d) => ({
          name: PLATFORM_LABELS[d.platform as Platform] ?? d.platform,
          value: d.count,
        })),
      },
    ],
  }
})

/** 素材类型分布（柱图） */
const mediaTypeOption = computed<EChartsOption | null>(() => {
  const data = stats.value?.by_media_type ?? []
  if (data.length === 0) return null
  return {
    animationDuration: 900,
    animationEasing: 'cubicOut',
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    xAxis: {
      type: 'category',
      data: data.map((d) => MEDIA_TYPE_LABELS[d.media_type] ?? d.media_type),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { fontSize: 11.5 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { type: 'dashed' } },
      axisLabel: { fontSize: 11 },
    },
    series: [
      {
        type: 'bar',
        barWidth: '46%',
        // 只有一种类型时 46% 会撑成半张卡片的大色块，看着像个色板而不是图表
        barMaxWidth: 72,
        itemStyle: { borderRadius: [6, 6, 0, 0] },
        animationDelay: (idx: number) => idx * 110,
        data: data.map((d) => d.count),
      },
    ],
  }
})

/** 近 N 天下载趋势（折线） */
const trendOption = computed<EChartsOption | null>(() => {
  const items = trend.value?.items ?? []
  if (items.length === 0) return null
  const shortDate = (d: string) => d.slice(5).replace('-', '/')
  return {
    animationDuration: 1100,
    animationEasing: 'cubicOut',
    grid: { left: 8, right: 18, top: 30, bottom: 6, containLabel: true },
    tooltip: { trigger: 'axis' },
    legend: { top: 0, right: 0, icon: 'roundRect', itemWidth: 10, itemHeight: 4 },
    xAxis: {
      type: 'category',
      boundaryGap: false,
      data: items.map((i) => shortDate(i.date)),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { type: 'dashed' } },
      axisLabel: { fontSize: 11 },
    },
    series: [
      {
        name: '下载数',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { width: 2.5 },
        areaStyle: { opacity: 0.12 },
        animationDelay: 150,
        data: items.map((i) => i.download_count),
      },
      {
        name: '入库数',
        type: 'line',
        smooth: true,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { width: 2, type: 'dashed' },
        animationDelay: 320,
        data: items.map((i) => i.material_count),
      },
    ],
  }
})

const hasAnyData = computed(() => (stats.value?.materials.total ?? 0) > 0)
</script>

<template>
  <div class="dashboard">
    <PageHeader
      eyebrow="01 — OVERVIEW"
      title="创作总览"
      description="素材获取、入库与创作工具的实时概览，所有数据来自本地服务。"
    >
      <template #actions>
        <el-button :loading="loading" @click="refreshAll">刷新</el-button>
        <el-button type="primary" @click="router.push('/download')">去下载素材</el-button>
      </template>
    </PageHeader>

    <!-- 后端不可用 -->
    <EmptyState
      v-if="error"
      error
      title="无法加载总览数据"
      description="后端服务 http://127.0.0.1:8000 未响应，请启动服务后重试。"
    >
      <el-button type="primary" @click="refreshAll">重新加载</el-button>
    </EmptyState>

    <template v-else>
      <!-- 提醒 -->
      <DashboardNotices v-if="stats?.notices?.length" :notices="stats.notices" class="dash-block" />

      <!-- ============ 指标带 ============ -->
      <section v-if="stats" class="wt-card wt-stat-band dash-block wt-reveal" v-reveal>
        <div class="wt-stat-band__lead">
          <span class="wt-stat-band__label">素材总数</span>
          <div class="wt-stat-band__value">
            <CountUp :value="stats.materials.total ?? 0" :format="formatNumber" />
          </div>
          <p class="wt-stat-band__sub">
            总时长 {{ formatDurationText(stats.materials.duration) }} · 今日下载 {{ stats.downloads.today ?? 0 }} 个
          </p>
          <div class="wt-stat-band__spark" aria-hidden="true">
            <span
              v-for="(v, i) in materialSpark"
              :key="i"
              :style="{ height: `${Math.max(12, Math.min(100, v * 100))}%`, '--i': i }"
            />
          </div>
        </div>

        <div class="wt-stat-band__grid">
          <div class="wt-stat">
            <span class="wt-stat__label">占用空间</span>
            <span class="wt-stat__value">
              <CountUp :value="stats.materials.size ?? 0" :format="formatBytesLong" />
            </span>
            <span class="wt-stat__sub">临时文件 {{ formatBytes(stats.storage.temp_size ?? 0) }}</span>
          </div>
          <div class="wt-stat">
            <span class="wt-stat__label">今日新增</span>
            <span class="wt-stat__value">
              <CountUp :value="stats.materials.today_added ?? 0" :format="formatNumber" />
            </span>
            <span class="wt-stat__sub">今日下载 {{ stats.downloads.today ?? 0 }} 个</span>
          </div>
          <div class="wt-stat">
            <span class="wt-stat__label">下载成功率</span>
            <span class="wt-stat__value">
              <CountUp :value="stats.downloads.success_rate ?? 0" :format="formatPercent" />
            </span>
            <span class="wt-stat__sub">
              累计 {{ formatNumber(stats.downloads.total ?? 0) }} · 失败 {{ stats.downloads.failed ?? 0 }}
            </span>
          </div>
          <div class="wt-stat">
            <span class="wt-stat__label">活跃任务</span>
            <span class="wt-stat__value">
              <CountUp :value="stats.tasks.active ?? 0" :format="formatNumber" />
            </span>
            <span class="wt-stat__sub">
              运行 {{ stats.tasks.running ?? 0 }} · 排队 {{ stats.tasks.queued ?? 0 }} · 暂停
              {{ stats.tasks.paused ?? 0 }}
            </span>
          </div>
        </div>
      </section>

      <!-- ============ 快速行动 ============ -->
      <section class="wt-cta-row dash-block" v-reveal-group>
        <div class="wt-reveal">
          <button
            v-magnetic
            v-tilt="{ max: 4 }"
            type="button"
            class="wt-cta wt-cta--primary"
            @click="router.push('/download')"
          >
            <span class="wt-cta__title">下载新素材</span>
            <span class="wt-cta__desc">粘贴 B站 / 抖音 链接，解析后一键入库</span>
            <span class="wt-cta__arrow">→</span>
          </button>
        </div>
        <div class="wt-reveal">
          <button
            v-magnetic
            v-tilt="{ max: 4 }"
            type="button"
            class="wt-cta"
            @click="router.push('/materials?import=1')"
          >
            <span class="wt-cta__title">导入本地素材</span>
            <span class="wt-cta__desc">把磁盘上的视频 / 音频 / 图片收进素材库</span>
            <span class="wt-cta__arrow">→</span>
          </button>
        </div>
        <div class="wt-reveal">
          <button
            v-magnetic
            v-tilt="{ max: 4 }"
            type="button"
            class="wt-cta"
            @click="router.push('/tools')"
          >
            <span class="wt-cta__title">打开创作工具</span>
            <span class="wt-cta__desc">格式转换、截取、配音提取与画质增强</span>
            <span class="wt-cta__arrow">→</span>
          </button>
        </div>
      </section>

      <!-- ============ 图表区 ============ -->
      <section class="dash-charts dash-block wt-reveal wt-reveal--soft" v-reveal>
        <div class="wt-card chart-card">
          <div class="wt-card__header">
            <span class="wt-card__title">下载趋势</span>
            <el-radio-group v-model="trendDays" size="small">
              <el-radio-button :value="7">近 7 天</el-radio-button>
              <el-radio-button :value="14">近 14 天</el-radio-button>
              <el-radio-button :value="30">近 30 天</el-radio-button>
            </el-radio-group>
          </div>
          <div class="wt-card__body">
            <ChartBox
              :option="trendOption"
              height="300px"
              :loading="trendLoading"
              empty-text="所选区间内没有下载记录"
            />
            <div v-if="trend" class="chart-card__foot text-xs text-muted">
              区间累计下载 {{ formatNumber(trend.total) }} 个
            </div>
          </div>
        </div>

        <div class="dash-dist">
          <div class="wt-card">
            <div class="wt-card__header">
              <span class="wt-card__title">平台分布</span>
            </div>
            <div class="wt-card__body">
              <ChartBox :option="platformOption" height="228px" :loading="loading" empty-text="暂无素材数据" />
            </div>
          </div>
          <div class="wt-card">
            <div class="wt-card__header">
              <span class="wt-card__title">类型分布</span>
            </div>
            <div class="wt-card__body">
              <ChartBox :option="mediaTypeOption" height="228px" :loading="loading" empty-text="暂无素材数据" />
            </div>
          </div>
        </div>
      </section>

      <!-- ============ 磁盘占用 + 素材健康 ============ -->
      <DashboardStorageRow :stats="stats" :loading="loading" class="dash-block wt-reveal wt-reveal--soft" v-reveal />

      <!-- ============ 最近动态 ============ -->
      <div class="wt-section-head">
        <span class="wt-section-head__index">LIVE</span>
        <span class="wt-section-head__title">最近动态</span>
        <span class="wt-section-head__hint">任务与素材的实时快照</span>
      </div>

      <section class="dash-feed wt-reveal wt-reveal--soft" v-reveal>
        <div class="wt-card">
          <div class="wt-card__header">
            <span class="wt-card__title">最近任务</span>
            <button type="button" class="wt-arrow-link" @click="router.push('/records')">
              查看全部<span class="wt-arrow-link__arrow">→</span>
            </button>
          </div>
          <div class="wt-card__body">
            <RecentTasksCard :tasks="stats?.recent_tasks ?? []" :loading="loading" @changed="fetchDashboard" />
          </div>
        </div>

        <div class="wt-card">
          <div class="wt-card__header">
            <span class="wt-card__title">最近入库素材</span>
            <button type="button" class="wt-arrow-link" @click="router.push('/materials')">
              进入素材库<span class="wt-arrow-link__arrow">→</span>
            </button>
          </div>
          <div class="wt-card__body">
            <RecentMaterialsCard :materials="stats?.recent_materials ?? []" :loading="loading" />
          </div>
        </div>
      </section>

      <EmptyState
        v-if="!loading && !hasAnyData"
        class="dash-block"
        title="欢迎使用创作工作台"
        description="还没有任何素材。粘贴一条 B站 或 抖音 链接开始下载，或从本地导入已有素材。"
      >
        <el-button type="primary" @click="router.push('/download')">开始下载</el-button>
        <el-button @click="router.push('/materials?import=1')">导入本地素材</el-button>
      </EmptyState>
    </template>
  </div>
</template>

<style scoped src="./DashboardView.css"></style>
