<script setup lang="ts">
/**
 * 创作工具卡片：名称 / 描述 / 可用性
 * 不可用时置灰，点击由父组件引导去「设置」配置依赖
 */
import { computed } from 'vue'
import type { ToolInfo } from '@/types/tool'

const props = defineProps<{ tool: ToolInfo }>()

const emit = defineEmits<{
  (e: 'open', tool: ToolInfo): void
}>()

const available = computed(() => props.tool.available !== false)
const missing = computed(() => props.tool.missing_deps ?? [])
</script>

<template>
  <button
    v-tilt="{ max: 3 }"
    type="button"
    class="tool-card wt-card"
    :class="{ 'is-disabled': !available }"
    :aria-disabled="!available"
    @click="emit('open', tool)"
  >
    <div class="tool-card__body">
      <div class="tool-card__head">
        <span class="tool-card__title">{{ tool.name }}</span>
        <el-tag v-if="!available" size="small" type="info" effect="plain">不可用</el-tag>
      </div>
      <p class="tool-card__desc">{{ tool.description }}</p>

      <div v-if="!available" class="tool-card__deps">
        <span>
          缺少 {{ missing.length ? missing.join('、') : '依赖组件' }}，请在「设置」中配置路径
        </span>
      </div>
      <div v-else class="tool-card__foot">
        <span class="text-xs">点击开始</span>
        <span class="tool-card__arrow">→</span>
      </div>
    </div>
  </button>
</template>

<style scoped>
.tool-card {
  display: flex;
  align-items: flex-start;
  gap: var(--sp-3);
  width: 100%;
  padding: var(--sp-5);
  border-radius: var(--r-xl);
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  color: inherit;
  /* 形变合成：3D 倾斜 + 悬浮抬升 */
  transform: perspective(900px) rotateX(var(--rx, 0deg)) rotateY(var(--ry, 0deg))
    translate3d(0, var(--ty, 0px), 0);
  transition: transform 0.55s var(--ease-out-expo), box-shadow var(--dur-base) var(--ease-out),
    border-color var(--dur-base) var(--ease-out), opacity var(--dur-base) var(--ease-out);
}

.tool-card:hover:not(.is-disabled) {
  --ty: -3px;
  box-shadow: var(--shadow-lg);
  border-color: var(--brand-primary-fade);
}

.tool-card:active:not(.is-disabled) {
  --ty: -1px;
}

.tool-card.is-disabled {
  opacity: 0.55;
  cursor: not-allowed;
  box-shadow: none;
}

.tool-card__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  width: 42px;
  height: 42px;
  border-radius: var(--r-md);
  background: var(--brand-gradient-soft);
  color: var(--brand-primary);
  font-size: 20px;
}

.tool-card.is-disabled .tool-card__icon {
  background: var(--bg-sunken);
  color: var(--text-muted);
}

.tool-card__body {
  flex: 1;
  min-width: 0;
}

.tool-card__head {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.tool-card__title {
  font-size: 15px;
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--text-primary);
}

.tool-card__desc {
  margin-top: 5px;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--text-secondary);
  min-height: 40px;
}

.tool-card__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  margin-top: var(--sp-3);
  color: var(--brand-primary);
  font-weight: 500;
}

.tool-card__arrow {
  transition: transform var(--dur-fast) var(--ease-spring);
}

.tool-card:hover:not(.is-disabled) .tool-card__arrow {
  transform: translateX(4px);
}

.tool-card__deps {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: var(--sp-3);
  padding: 6px var(--sp-3);
  border-radius: var(--r-sm);
  background: var(--accent-amber-soft);
  color: var(--accent-amber);
  font-size: 11.5px;
  line-height: 1.5;
}
</style>
