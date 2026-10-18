<script setup lang="ts">
/**
 * 首页「磁盘占用 + 素材健康」一行：磁盘使用率进度条 + 重复/丢失/成功率快捷入口
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { formatBytes, formatNumber } from '@/utils/format'
import type { DashboardStats } from '@/types'

const props = defineProps<{
  stats: DashboardStats | null
  loading?: boolean
}>()

const router = useRouter()

const diskPercent = computed(() => Number(props.stats?.storage.usage_percent ?? 0))

/** 磁盘占用语气：>=90% 危险，>=80% 警告 */
const diskTone = computed(() => {
  if (diskPercent.value >= 90) return 'is-danger'
  if (diskPercent.value >= 80) return 'is-warning'
  return 'is-ok'
})

const diskColor = computed(() =>
  diskPercent.value >= 90
    ? 'var(--accent-rose)'
    : diskPercent.value >= 80
      ? 'var(--accent-amber)'
      : 'var(--brand-primary)',
)

const missingCount = computed(() => props.stats?.missing_count ?? 0)
</script>

<template>
  <div class="dashboard__row dashboard__row--disk mb-4">
    <!-- 磁盘占用 -->
    <div class="wt-card dashboard__disk">
      <div class="wt-card__header">
        <span class="wt-card__title"><el-icon><Coin /></el-icon>磁盘占用</span>
        <span class="text-xs text-muted">
          剩余 {{ formatBytes(stats?.storage.disk_free ?? 0) }}
        </span>
      </div>
      <div class="wt-card__body">
        <div class="disk-bar" :class="diskTone">
          <div class="disk-bar__head">
            <span class="text-sm text-secondary">已使用</span>
            <span class="disk-bar__percent mono">{{ diskPercent.toFixed(1) }}%</span>
          </div>
          <el-progress
            :percentage="Math.min(100, diskPercent)"
            :stroke-width="10"
            :show-text="false"
            :color="diskColor"
          />
          <div class="disk-bar__foot text-xs text-muted">
            <span>素材库 {{ formatBytes(stats?.storage.library_size ?? 0) }}</span>
            <span v-if="diskPercent >= 80" class="text-amber">磁盘空间紧张，建议清理</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 素材健康 -->
    <div class="wt-card dashboard__dedup">
      <div class="wt-card__header">
        <span class="wt-card__title"><el-icon><CopyDocument /></el-icon>素材健康</span>
      </div>
      <div class="wt-card__body health">
        <button class="health__item" type="button" @click="router.push('/materials?tab=dedup')">
          <span class="health__value text-amber">
            {{ stats?.duplicates.group_count ?? 0 }}
          </span>
          <span class="health__label">重复分组</span>
          <span class="health__hint">
            可释放 {{ formatBytes(stats?.duplicates.wasted_bytes ?? 0) }}
          </span>
        </button>

        <button class="health__item" type="button" @click="router.push('/materials?status=missing')">
          <span class="health__value" :class="{ 'text-rose': missingCount > 0 }">
            {{ missingCount }}
          </span>
          <span class="health__label">文件丢失</span>
          <span class="health__hint">建议重新下载或移除记录</span>
        </button>

        <button class="health__item" type="button" @click="router.push('/materials')">
          <span class="health__value text-emerald">
            {{ formatNumber(stats?.downloads.success_rate ?? 0) }}%
          </span>
          <span class="health__label">下载成功</span>
          <span class="health__hint">近期待办与失败任务可重试</span>
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped src="./DashboardStorageRow.css"></style>
