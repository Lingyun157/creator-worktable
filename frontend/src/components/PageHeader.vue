<script setup lang="ts">
/**
 * 页面 Hero（独立站式编辑排版）：
 * 眉题（编号 + 章节名）+ 大号展示标题 + 描述 + 右侧动作插槽
 */
defineProps<{
  title: string
  description?: string
  /** 眉题，如「02 — ACQUIRE」 */
  eyebrow?: string
}>()
</script>

<template>
  <header class="hero">
    <div class="hero__text">
      <span v-if="eyebrow" class="hero__eyebrow">{{ eyebrow }}</span>
      <h2 class="hero__title">{{ title }}</h2>
      <p v-if="description" class="hero__desc">{{ description }}</p>
    </div>
    <div v-if="$slots.actions" class="hero__actions">
      <slot name="actions" />
    </div>
  </header>
</template>

<style scoped>
.hero {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--sp-6);
  flex-wrap: wrap;
  margin-bottom: var(--sp-7);
}

.hero__text {
  min-width: 0;
}

/* 入场编排：眉题 → 标题 → 描述 → 动作，依次上浮落位 */
.hero__eyebrow {
  display: block;
  margin-bottom: var(--sp-3);
  font-size: 11.5px;
  font-weight: 700;
  letter-spacing: 0.18em;
  color: var(--brand-primary);
  animation: wt-rise 0.7s var(--ease-out-expo) 0.06s backwards;
}

.hero__title {
  font-size: var(--display-1);
  font-weight: 700;
  letter-spacing: -0.035em;
  line-height: 1.08;
  color: var(--text-primary);
  animation: wt-rise 0.8s var(--ease-out-expo) 0.12s backwards;
}

.hero__desc {
  max-width: 640px;
  margin-top: var(--sp-3);
  font-size: 14.5px;
  line-height: 1.65;
  color: var(--text-secondary);
  animation: wt-rise 0.8s var(--ease-out-expo) 0.2s backwards;
}

.hero__actions {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
  padding-bottom: 4px;
  animation: wt-rise 0.7s var(--ease-out-expo) 0.28s backwards;
}

@media (max-width: 640px) {
  .hero {
    align-items: flex-start;
  }
}
</style>
