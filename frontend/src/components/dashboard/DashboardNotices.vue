<script setup lang="ts">
/**
 * 首页提醒列表（dashboard.notices）：重复素材、丢失文件、可释放空间等，可点击跳转
 */
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import type { DashboardNotice } from '@/types'

const props = defineProps<{
  notices: DashboardNotice[]
}>()

const router = useRouter()

const LEVEL_META: Record<
  DashboardNotice['level'],
  { icon: string; tone: string }
> = {
  info: { icon: 'InfoFilled', tone: 'info' },
  success: { icon: 'CircleCheckFilled', tone: 'success' },
  warning: { icon: 'WarningFilled', tone: 'warning' },
  error: { icon: 'CircleCloseFilled', tone: 'error' },
}

const items = computed(() => props.notices ?? [])

function meta(level: DashboardNotice['level']) {
  return LEVEL_META[level] ?? LEVEL_META.info
}

/** 跳转到提醒指定的页面（action 形如 /materials?only_duplicate=true） */
function go(notice: DashboardNotice) {
  if (!notice.action) return
  const action = notice.action
  const [path, query] = action.split('?')
  if (!path) return
  void router.push({ path, query: query ? Object.fromEntries(new URLSearchParams(query)) : undefined })
}
</script>

<template>
  <div v-if="items.length" class="notices">
    <button
      v-for="(n, i) in items"
      :key="`${n.code}-${i}`"
      type="button"
      class="notice"
      :class="[`notice--${meta(n.level).tone}`, { 'is-clickable': Boolean(n.action) }]"
      @click="go(n)"
    >
      <el-icon class="notice__icon"><component :is="meta(n.level).icon" /></el-icon>
      <span class="notice__text">{{ n.message }}</span>
      <el-icon v-if="n.action" class="notice__arrow"><ArrowRight /></el-icon>
    </button>
  </div>
</template>

<style scoped>
.notices {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
}

.notice {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  width: 100%;
  padding: 10px var(--sp-4);
  border: 1px solid var(--tone-border);
  border-radius: var(--r-md);
  background: var(--tone-bg);
  color: var(--text-primary);
  font-family: inherit;
  font-size: 13px;
  text-align: left;
  cursor: default;
  transition: all var(--dur-fast) var(--ease-out);
}

.notice.is-clickable {
  cursor: pointer;
}
.notice.is-clickable:hover {
  transform: translateX(3px);
  border-color: var(--tone-color);
}

.notice--info {
  --tone-color: var(--brand-primary);
  --tone-bg: var(--brand-primary-soft);
  --tone-border: var(--brand-primary-fade);
}
.notice--success {
  --tone-color: var(--accent-emerald);
  --tone-bg: var(--accent-emerald-soft);
  --tone-border: rgba(16, 185, 129, 0.22);
}
.notice--warning {
  --tone-color: var(--accent-amber);
  --tone-bg: var(--accent-amber-soft);
  --tone-border: rgba(245, 158, 11, 0.24);
}
.notice--error {
  --tone-color: var(--accent-rose);
  --tone-bg: rgba(244, 63, 94, 0.08);
  --tone-border: rgba(244, 63, 94, 0.24);
}

.notice__icon {
  flex-shrink: 0;
  font-size: 15px;
  color: var(--tone-color);
}

.notice__text {
  flex: 1;
  min-width: 0;
}

.notice__arrow {
  flex-shrink: 0;
  color: var(--tone-color);
  font-size: 13px;
}
</style>
