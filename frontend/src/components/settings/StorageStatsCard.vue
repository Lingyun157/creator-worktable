<script setup lang="ts">
/**
 * 存储占用统计（API.md 15.5 GET /settings/storage/stats）
 */
import { computed, onMounted, ref } from 'vue'
import { settingApi } from '@/api'
import type { StorageStats } from '@/types'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types'
import { formatBytes, formatNumber, formatPercent } from '@/utils/format'
import EmptyState from '@/components/EmptyState.vue'
import StatCard from '@/components/StatCard.vue'
import SettingsSection from './SettingsSection.vue'

const stats = ref<StorageStats | null>(null)
const loading = ref(false)
const failed = ref(false)

/** 磁盘占用警戒线（%） */
const DISK_WARN_PERCENT = 85

const diskUsage = computed(() => stats.value?.disk.usage_percent ?? 0)
const diskDanger = computed(() => diskUsage.value >= DISK_WARN_PERCENT)

async function load() {
  loading.value = true
  try {
    stats.value = await settingApi.storageStats()
    failed.value = false
  } catch {
    stats.value = null
    failed.value = true
  } finally {
    loading.value = false
  }
}

/** 横向条形数据：按最大值归一化 */
function barsOf(source: Record<string, number> | undefined, labels: Record<string, string>) {
  const entries = Object.entries(source ?? {})
  const max = Math.max(1, ...entries.map(([, v]) => v))
  return entries
    .sort((a, b) => b[1] - a[1])
    .map(([key, value]) => ({
      key,
      name: labels[key] ?? key,
      value,
      percent: Math.round((value / max) * 100),
    }))
}

const categoryBars = computed(() => {
  const list = stats.value?.by_category ?? []
  const max = Math.max(1, ...list.map((c) => c.size))
  return [...list]
    .sort((a, b) => b.size - a.size)
    .map((c) => ({
      id: c.id,
      name: c.name,
      count: c.count,
      size: c.size,
      percent: Math.round((c.size / max) * 100),
    }))
})

const platformBars = computed(() => barsOf(stats.value?.by_platform, { ...PLATFORM_LABELS }))
const mediaTypeBars = computed(() => barsOf(stats.value?.by_media_type, { ...MEDIA_TYPE_LABELS }))

onMounted(load)
</script>

<template>
  <SettingsSection
    id="stats"
    title="存储占用统计"
    icon="PieChart"
    description="素材库体积构成与磁盘余量，磁盘占用超过 85% 时会告警。"
  >
    <template #actions>
      <el-button size="small" :loading="loading" @click="load">刷新统计</el-button>
    </template>

    <el-skeleton v-if="loading && !stats" :rows="4" animated />

    <EmptyState
      v-else-if="!stats"
      size="small"
      error
      icon="PieChart"
      title="存储统计不可用"
      description="无法获取存储占用数据，请确认后端服务已启动后重试。"
    >
      <el-button type="primary" size="small" @click="load">重新加载</el-button>
    </EmptyState>

    <template v-else>
      <div class="wt-grid-stats">
        <StatCard
          label="素材总量"
          :value="formatNumber(stats.library_count)"
          icon="Files"
          sub="素材库登记条目"
        />
        <StatCard
          label="素材占用"
          :value="formatBytes(stats.library_size)"
          icon="FolderOpened"
          tone="emerald"
          sub="素材文件总体积"
        />
        <StatCard
          label="临时文件"
          :value="formatBytes(stats.temp_size)"
          icon="Timer"
          tone="amber"
          sub="可在数据清理中释放"
        />
        <StatCard
          label="缓存占用"
          :value="formatBytes(stats.cache_size)"
          icon="Collection"
          tone="violet"
          sub="缩略图与解析缓存"
        />
      </div>

      <div class="disk-block">
        <div class="flex-between gap-3">
          <div class="disk-block__title">
            <el-icon><Coin /></el-icon>
            <span>磁盘占用</span>
            <span class="mono text-muted text-xs">{{ stats.disk.path }}</span>
          </div>
          <el-tag v-if="diskDanger" size="small" type="danger" effect="plain">
            磁盘空间紧张
          </el-tag>
        </div>

        <el-progress
          class="mt-3"
          :percentage="Math.min(100, Math.round(diskUsage))"
          :stroke-width="12"
          :color="diskDanger ? 'var(--accent-rose)' : 'var(--brand-primary)'"
          :status="diskDanger ? 'exception' : undefined"
        />

        <div class="disk-block__meta">
          <span>已用 {{ formatBytes(stats.disk.used) }}</span>
          <span>可用 {{ formatBytes(stats.disk.free) }}</span>
          <span>总容量 {{ formatBytes(stats.disk.total) }}</span>
          <span :class="{ 'is-danger': diskDanger }">占用率 {{ formatPercent(diskUsage) }}</span>
        </div>

        <p v-if="diskDanger" class="disk-block__warn">
          <el-icon><WarningFilled /></el-icon>
          <span>磁盘占用已超过 {{ DISK_WARN_PERCENT }}%，建议先清理临时文件或缓存。</span>
        </p>
      </div>

      <div class="bars-section">
        <div class="bars-col">
          <div class="bars-col__title">按分类</div>
          <EmptyState
            v-if="!categoryBars.length"
            size="small"
            icon="Files"
            title="暂无分类占用数据"
          />
          <ul v-else class="bars">
            <li v-for="item in categoryBars" :key="item.id" class="bar">
              <div class="bar__head">
                <span class="ellipsis">{{ item.name }}</span>
                <span class="bar__value">{{ formatBytes(item.size) }} · {{ item.count }} 个</span>
              </div>
              <div class="bar__track">
                <span class="bar__fill" :style="{ width: `${Math.max(2, item.percent)}%` }" />
              </div>
            </li>
          </ul>
        </div>

        <div class="bars-col">
          <div class="bars-col__title">按平台</div>
          <EmptyState
            v-if="!platformBars.length"
            size="small"
            icon="Platform"
            title="暂无平台占用数据"
          />
          <ul v-else class="bars">
            <li v-for="item in platformBars" :key="item.key" class="bar">
              <div class="bar__head">
                <span class="ellipsis">{{ item.name }}</span>
                <span class="bar__value">{{ formatBytes(item.value) }}</span>
              </div>
              <div class="bar__track">
                <span class="bar__fill" :style="{ width: `${Math.max(2, item.percent)}%` }" />
              </div>
            </li>
          </ul>
        </div>

        <div class="bars-col">
          <div class="bars-col__title">按素材类型</div>
          <EmptyState
            v-if="!mediaTypeBars.length"
            size="small"
            icon="VideoCamera"
            title="暂无类型占用数据"
          />
          <ul v-else class="bars">
            <li v-for="item in mediaTypeBars" :key="item.key" class="bar">
              <div class="bar__head">
                <span class="ellipsis">{{ item.name }}</span>
                <span class="bar__value">{{ formatBytes(item.value) }}</span>
              </div>
              <div class="bar__track">
                <span class="bar__fill" :style="{ width: `${Math.max(2, item.percent)}%` }" />
              </div>
            </li>
          </ul>
        </div>
      </div>

      <p class="stats-footer text-xs text-muted">
        下载目录：<span class="mono">{{ stats.download_dir || '—' }}</span>
      </p>
    </template>
  </SettingsSection>
</template>

<style scoped>
.disk-block {
  margin-top: var(--sp-5);
  padding: var(--sp-4);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.disk-block__title {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13.5px;
  font-weight: 600;
}

.disk-block__meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--sp-4);
  margin-top: var(--sp-3);
  font-size: 12.5px;
  color: var(--text-secondary);
}
.disk-block__meta .is-danger {
  color: var(--accent-rose);
  font-weight: 600;
}

.disk-block__warn {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: var(--sp-2);
  font-size: 12.5px;
  color: var(--accent-rose);
}

.bars-section {
  display: grid;
  gap: var(--sp-5);
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  margin-top: var(--sp-5);
}

.bars-col__title {
  margin-bottom: var(--sp-3);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.bars {
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
}

.bar__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--sp-3);
  font-size: 12.5px;
  color: var(--text-secondary);
}

.bar__value {
  flex-shrink: 0;
  color: var(--text-muted);
  font-size: 12px;
}

.bar__track {
  height: 7px;
  margin-top: 5px;
  border-radius: var(--r-full);
  background: var(--bg-sunken);
  overflow: hidden;
}

.bar__fill {
  display: block;
  height: 100%;
  border-radius: var(--r-full);
  background: var(--brand-gradient);
}

.stats-footer {
  margin-top: var(--sp-4);
}
</style>
