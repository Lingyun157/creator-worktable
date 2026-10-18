<script setup lang="ts">
/**
 * ECharts 容器：统一处理初始化 / 销毁 / 自适应尺寸 / 主题切换
 */
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import * as echarts from 'echarts'
import type { EChartsOption } from 'echarts'
import { useSettingStore } from '@/stores'

const props = withDefaults(
  defineProps<{
    option: EChartsOption | null
    height?: string
    /** 无数据时展示的文案 */
    emptyText?: string
    loading?: boolean
  }>(),
  { height: '260px', emptyText: '暂无数据', loading: false },
)

const settingStore = useSettingStore()
const containerRef = ref<HTMLDivElement>()
const chart = shallowRef<echarts.ECharts>()
let observer: ResizeObserver | null = null

/** 读取当前主题下的图表配色（跟随 CSS 变量） */
function readTokens() {
  const style = getComputedStyle(document.documentElement)
  const pick = (name: string, fallback: string) => style.getPropertyValue(name).trim() || fallback
  return {
    text: pick('--text-primary', '#1a2036'),
    muted: pick('--text-muted', '#949cb2'),
    border: pick('--border-light', '#eef1f8'),
    primary: pick('--brand-primary', '#4c7df9'),
    violet: pick('--brand-violet', '#7c5cff'),
    cyan: pick('--brand-cyan', '#0ea5b7'),
    amber: pick('--accent-amber', '#f59e0b'),
    emerald: pick('--accent-emerald', '#10b981'),
    rose: pick('--accent-rose', '#f43f5e'),
    surface: pick('--bg-surface', '#ffffff'),
  }
}

/** 把主题色注入到 option 的通用默认项里 */
function withTheme(option: EChartsOption): EChartsOption {
  const t = readTokens()
  const base: EChartsOption = {
    color: [t.primary, t.violet, t.cyan, t.amber, t.emerald, t.rose],
    textStyle: { color: t.muted, fontFamily: 'PingFang SC, Microsoft YaHei, sans-serif' },
    tooltip: {
      backgroundColor: t.surface,
      borderColor: t.border,
      borderWidth: 1,
      textStyle: { color: t.text, fontSize: 12 },
      extraCssText: 'box-shadow: 0 6px 18px rgba(24,32,58,0.12); border-radius: 10px;',
      ...(option.tooltip as object),
    },
  }
  return { ...base, ...option, tooltip: { ...base.tooltip, ...(option.tooltip as object) } }
}

function render() {
  if (!containerRef.value || !props.option) return
  if (!chart.value) {
    chart.value = echarts.init(containerRef.value)
  }
  chart.value.setOption(withTheme(props.option), true)
  chart.value.resize()
}

function resize() {
  chart.value?.resize()
}

onMounted(() => {
  render()
  if (typeof ResizeObserver !== 'undefined' && containerRef.value) {
    observer = new ResizeObserver(() => resize())
    observer.observe(containerRef.value)
  } else {
    window.addEventListener('resize', resize)
  }
})

onBeforeUnmount(() => {
  observer?.disconnect()
  observer = null
  window.removeEventListener('resize', resize)
  chart.value?.dispose()
  chart.value = undefined
})

// option 变化重新渲染
watch(() => props.option, () => render(), { deep: true })
// 主题切换时重建（ECharts 颜色不随 CSS 变量自动更新）
watch(() => settingStore.isDark, () => render())

defineExpose({ resize, getChart: () => chart.value })
</script>

<template>
  <div class="chart-box" :style="{ height }">
    <div v-if="loading" v-loading="true" class="chart-box__loading" element-loading-background="transparent" />
    <div
      v-else-if="!option"
      class="chart-box__empty"
    >
      <el-icon><DataLine /></el-icon>
      <span>{{ emptyText }}</span>
    </div>
    <div v-show="!loading && option" ref="containerRef" class="chart-box__canvas" />
  </div>
</template>

<style scoped>
.chart-box {
  position: relative;
  width: 100%;
  min-height: 120px;
}

.chart-box__canvas {
  width: 100%;
  height: 100%;
}

.chart-box__loading,
.chart-box__empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: var(--sp-2);
  color: var(--text-muted);
  font-size: 13px;
}
.chart-box__empty .el-icon {
  font-size: 22px;
  opacity: 0.5;
}
</style>
