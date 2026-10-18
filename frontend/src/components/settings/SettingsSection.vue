<script setup lang="ts">
/** 设置分组卡片外壳：标题 + 说明 + 右侧操作插槽 + 内容区 */
defineProps<{
  title: string
  /** Element Plus 图标名 */
  icon?: string
  description?: string
}>()
</script>

<template>
  <section class="wt-card settings-section">
    <header class="wt-card__header">
      <div class="settings-section__head">
        <span v-if="icon" class="settings-section__icon">
          <el-icon><component :is="icon" /></el-icon>
        </span>
        <div class="settings-section__text">
          <h3 class="wt-card__title">{{ title }}</h3>
          <p v-if="description" class="settings-section__desc">{{ description }}</p>
        </div>
      </div>
      <div v-if="$slots.actions" class="settings-section__actions">
        <slot name="actions" />
      </div>
    </header>

    <div class="wt-card__body">
      <slot />
    </div>
  </section>
</template>

<style scoped>
.settings-section {
  scroll-margin-top: 84px;
}

.settings-section__head {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
  min-width: 0;
}

.settings-section__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 32px;
  height: 32px;
  border-radius: var(--r-md);
  background: var(--brand-gradient-soft);
  color: var(--brand-primary);
  font-size: 16px;
}

.settings-section__text {
  min-width: 0;
}

.settings-section__desc {
  margin-top: 2px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-muted);
}

.settings-section__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-shrink: 0;
}
</style>
