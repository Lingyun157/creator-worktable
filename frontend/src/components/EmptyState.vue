<script setup lang="ts">
/**
 * 统一空状态组件：全站空数据、加载失败、无结果都走这里
 */
withDefaults(
  defineProps<{
    /** 图标名（Element Plus 图标） */
    icon?: string
    title?: string
    description?: string
    /** 尺寸 */
    size?: 'small' | 'default' | 'large'
    /** 是否显示为错误态（红色调） */
    error?: boolean
    /** 是否显示为加载态 */
    loading?: boolean
  }>(),
  {
    icon: 'Box',
    title: '暂无数据',
    description: '',
    size: 'default',
    error: false,
    loading: false,
  },
)
</script>

<template>
  <div class="empty-state" :class="[`empty-state--${size}`, { 'is-error': error }]">
    <template v-if="loading">
      <el-icon class="empty-state__spinner"><Loading /></el-icon>
    </template>
    <template v-else>
      <div class="empty-state__icon">
        <el-icon><component :is="icon" /></el-icon>
      </div>
    </template>

    <div class="empty-state__title">{{ loading ? '加载中…' : title }}</div>
    <p v-if="description && !loading" class="empty-state__desc">{{ description }}</p>

    <div v-if="$slots.default" class="empty-state__actions">
      <slot />
    </div>

    <div v-if="$slots.extra" class="empty-state__extra">
      <slot name="extra" />
    </div>
  </div>
</template>

<style scoped>
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: var(--sp-8) var(--sp-5);
  text-align: center;
  color: var(--text-secondary);
}

.empty-state__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 64px;
  height: 64px;
  margin-bottom: var(--sp-4);
  border-radius: var(--r-xl);
  background: var(--brand-gradient-soft);
  color: var(--brand-primary);
  font-size: 28px;
}

.empty-state__spinner {
  margin-bottom: var(--sp-4);
  font-size: 26px;
  color: var(--brand-primary);
  animation: es-spin 1s linear infinite;
}

@keyframes es-spin {
  to {
    transform: rotate(360deg);
  }
}

.empty-state__title {
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}

.empty-state__desc {
  max-width: 460px;
  margin-top: var(--sp-2);
  font-size: 13px;
  line-height: 1.7;
  color: var(--text-muted);
}

.empty-state__actions {
  margin-top: var(--sp-4);
  display: flex;
  gap: var(--sp-2);
  flex-wrap: wrap;
  justify-content: center;
}

.empty-state__extra {
  width: 100%;
  margin-top: var(--sp-5);
}

/* 尺寸变体 */
.empty-state--small {
  padding: var(--sp-5) var(--sp-4);
}
.empty-state--small .empty-state__icon {
  width: 44px;
  height: 44px;
  font-size: 20px;
  margin-bottom: var(--sp-3);
}

.empty-state--large {
  padding: 72px var(--sp-6);
}
.empty-state--large .empty-state__icon {
  width: 78px;
  height: 78px;
  font-size: 34px;
}

/* 错误态 */
.empty-state.is-error .empty-state__icon {
  background: rgba(244, 63, 94, 0.1);
  color: var(--accent-rose);
}
</style>
