<script setup lang="ts">
/** 首页统计卡片：图标 + 主数值 + 副信息 + 可选迷你趋势条 */
withDefaults(
  defineProps<{
    label: string
    value: string | number
    icon?: string
    /** 强调色：primary / amber / emerald / rose / violet */
    tone?: 'primary' | 'amber' | 'emerald' | 'rose' | 'violet'
    /** 副标题（如"较昨日 +3"） */
    sub?: string
    /** 副标题语气 */
    subTone?: 'default' | 'up' | 'down'
    /** 迷你趋势数据 0~1 数组 */
    spark?: number[]
    loading?: boolean
  }>(),
  { tone: 'primary', icon: 'DataLine', sub: '', subTone: 'default', loading: false },
)
</script>

<template>
  <div class="stat-card wt-card wt-card--hover" :class="`stat-card--${tone}`">
    <div class="stat-card__top">
      <span class="stat-card__label">{{ label }}</span>
      <span v-if="icon" class="stat-card__icon">
        <el-icon><component :is="icon" /></el-icon>
      </span>
    </div>

    <el-skeleton v-if="loading" :rows="1" animated class="mt-3" />

    <template v-else>
      <div class="stat-card__value">{{ value }}</div>
      <div
        v-if="sub"
        class="stat-card__sub"
        :class="{ 'is-up': subTone === 'up', 'is-down': subTone === 'down' }"
      >
        {{ sub }}
      </div>
    </template>

    <div v-if="spark?.length" class="stat-card__spark" aria-hidden="true">
      <span
        v-for="(v, i) in spark"
        :key="i"
        :style="{ height: `${Math.max(12, Math.min(100, v * 100))}%` }"
      />
    </div>
  </div>
</template>

<style scoped>
.stat-card {
  position: relative;
  padding: var(--sp-4) var(--sp-5);
  overflow: hidden;
}

.stat-card::after {
  content: '';
  position: absolute;
  inset: 0 auto 0 0;
  width: 3px;
  background: var(--tone-color);
  opacity: 0.85;
}

.stat-card--primary {
  --tone-color: var(--brand-primary);
  --tone-soft: var(--brand-primary-soft);
}
.stat-card--amber {
  --tone-color: var(--accent-amber);
  --tone-soft: var(--accent-amber-soft);
}
.stat-card--emerald {
  --tone-color: var(--accent-emerald);
  --tone-soft: var(--accent-emerald-soft);
}
.stat-card--rose {
  --tone-color: var(--accent-rose);
  --tone-soft: rgba(244, 63, 94, 0.1);
}
.stat-card--violet {
  --tone-color: var(--brand-violet);
  --tone-soft: rgba(124, 92, 255, 0.1);
}

.stat-card__top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-2);
}

.stat-card__label {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--text-secondary);
  letter-spacing: 0.01em;
}

.stat-card__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: var(--r-sm);
  background: var(--tone-soft);
  color: var(--tone-color);
  font-size: 15px;
}

.stat-card__value {
  margin-top: var(--sp-2);
  font-size: 25px;
  font-weight: 650;
  letter-spacing: -0.02em;
  line-height: 1.15;
  color: var(--text-primary);
  font-variant-numeric: tabular-nums;
}

.stat-card__sub {
  margin-top: 3px;
  font-size: 12px;
  color: var(--text-muted);
}
.stat-card__sub.is-up {
  color: var(--accent-emerald);
}
.stat-card__sub.is-down {
  color: var(--accent-rose);
}

.stat-card__spark {
  display: flex;
  align-items: flex-end;
  gap: 2px;
  height: 26px;
  margin-top: var(--sp-3);
}
.stat-card__spark span {
  flex: 1;
  min-height: 2px;
  border-radius: 2px 2px 0 0;
  background: var(--tone-color);
  opacity: 0.28;
}
</style>
