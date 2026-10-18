<script setup lang="ts">
/** 页面标题区：标题 + 描述 + 右侧操作插槽 */
defineProps<{
  title: string
  description?: string
  icon?: string
}>()
</script>

<template>
  <header class="page-header">
    <div class="page-header__main">
      <div v-if="icon" class="page-header__icon">
        <el-icon><component :is="icon" /></el-icon>
      </div>
      <div class="page-header__text">
        <h2 class="page-header__title">{{ title }}</h2>
        <p v-if="description" class="page-header__desc">{{ description }}</p>
      </div>
    </div>
    <div v-if="$slots.actions" class="page-header__actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-5);
  margin-bottom: var(--sp-5);
  flex-wrap: wrap;
}

.page-header__main {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
  min-width: 0;
}

.page-header__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: var(--r-md);
  background: var(--brand-gradient-soft);
  color: var(--brand-primary);
  font-size: 20px;
}

.page-header__title {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: -0.015em;
}

.page-header__desc {
  margin-top: 3px;
  font-size: 13px;
  color: var(--text-secondary);
  max-width: 720px;
  line-height: 1.6;
}

.page-header__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}
</style>
