<script setup lang="ts">
/**
 * 创作工具卡片：名称 / 描述 / 图标 / 可用性
 * 不可用时置灰，点击由父组件引导去「设置」配置依赖
 */
import { computed, getCurrentInstance, type Component } from 'vue'
import { MagicStick } from '@element-plus/icons-vue'
import type { ToolInfo } from '@/types/tool'

const props = defineProps<{ tool: ToolInfo }>()

const emit = defineEmits<{
  (e: 'open', tool: ToolInfo): void
}>()

/** 后端 icon 字符串 → Element Plus 图标名（找不到时用 key 兜底，最后 MagicStick） */
const ICON_ALIAS: Record<string, string> = {
  swap: 'Switch',
  convert: 'Switch',
  scissors: 'Scissor',
  trim: 'Scissor',
  audio: 'Headset',
  extract_audio: 'Headset',
  compress: 'Odometer',
  duration: 'Timer',
  timer: 'Timer',
  subtitle: 'ChatLineSquare',
  crop: 'Crop',
  crop_cover: 'Crop',
}

const app = getCurrentInstance()?.appContext.app

const icon = computed<Component>(() => {
  const names = [
    ICON_ALIAS[props.tool.icon],
    props.tool.icon,
    ICON_ALIAS[props.tool.key],
    props.tool.key,
  ].filter((n): n is string => Boolean(n))
  for (const name of names) {
    const found = app?.component(name)
    if (found) return found as Component
  }
  return MagicStick
})

const available = computed(() => props.tool.available !== false)
const missing = computed(() => props.tool.missing_deps ?? [])
</script>

<template>
  <button
    type="button"
    class="tool-card wt-card"
    :class="{ 'is-disabled': !available }"
    :aria-disabled="!available"
    @click="emit('open', tool)"
  >
    <div class="tool-card__icon">
      <el-icon><component :is="icon" /></el-icon>
    </div>

    <div class="tool-card__body">
      <div class="tool-card__head">
        <span class="tool-card__title">{{ tool.name }}</span>
        <el-tag v-if="!available" size="small" type="info" effect="plain">不可用</el-tag>
      </div>
      <p class="tool-card__desc">{{ tool.description }}</p>

      <div v-if="!available" class="tool-card__deps">
        <el-icon><WarningFilled /></el-icon>
        <span>
          缺少 {{ missing.length ? missing.join('、') : '依赖组件' }}，请在「设置」中配置路径
        </span>
      </div>
      <div v-else class="tool-card__foot">
        <span class="text-xs text-muted">点击开始</span>
        <el-icon class="tool-card__arrow"><ArrowRight /></el-icon>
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
  padding: var(--sp-4);
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  color: inherit;
}

.tool-card:hover:not(.is-disabled) {
  box-shadow: var(--shadow-md);
  border-color: var(--brand-primary-fade);
  transform: translateY(-2px);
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
  font-size: 14.5px;
  font-weight: 600;
  color: var(--text-primary);
}

.tool-card__desc {
  margin-top: 4px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-secondary);
  min-height: 40px;
}

.tool-card__foot {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  margin-top: var(--sp-2);
  color: var(--brand-primary);
}

.tool-card__arrow {
  transition: transform var(--dur-fast) var(--ease-out);
}

.tool-card:hover:not(.is-disabled) .tool-card__arrow {
  transform: translateX(3px);
}

.tool-card__deps {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: var(--sp-2);
  padding: 6px var(--sp-2);
  border-radius: var(--r-sm);
  background: var(--accent-amber-soft);
  color: var(--accent-amber);
  font-size: 11.5px;
  line-height: 1.5;
}
</style>
