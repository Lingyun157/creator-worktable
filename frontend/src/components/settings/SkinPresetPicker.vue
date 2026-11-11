<script setup lang="ts">
/**
 * 界面皮肤预设选择器（设置页「界面与更新」）
 *
 * 这里是即时生效项：点选后由 useSkin().setSkin 立刻换层 + 静默落库，
 * 同时 emit change 让设置页草稿同步，避免被「有未保存的更改」误判。
 */
import { Select } from '@element-plus/icons-vue'
import type { SkinId } from '@/types'
import { useSkin } from '@/skins'

const props = defineProps<{
  modelValue: SkinId
  disabled?: boolean
}>()

const emit = defineEmits<{
  (e: 'change', id: SkinId): void
}>()

const { presets, setSkin } = useSkin()

function choose(id: SkinId): void {
  if (props.disabled || id === props.modelValue) return
  setSkin(id)
  emit('change', id)
}
</script>

<template>
  <div class="skin-picker" role="radiogroup" aria-label="界面皮肤预设">
    <button
      v-for="preset in presets"
      :key="preset.id"
      type="button"
      class="skin-picker__item"
      :class="{ 'is-active': modelValue === preset.id }"
      role="radio"
      :aria-checked="modelValue === preset.id"
      :disabled="disabled"
      @click="choose(preset.id)"
    >
      <span class="skin-picker__preview" :class="`skin-picker__preview--${preset.id}`" aria-hidden="true">
        <template v-if="preset.id === 'aemeath'">
          <img src="/art/bgm-aemeath.webp" alt="" />
          <span class="skin-picker__glow" />
          <span class="skin-picker__crystal" />
        </template>
        <template v-else-if="preset.id === 'custom'">
          <span class="skin-picker__diy">DIY</span>
          <span class="skin-picker__swatch" />
          <span class="skin-picker__line" />
        </template>
        <template v-else>
          <span class="skin-picker__bar" />
          <span class="skin-picker__line" />
          <span class="skin-picker__line skin-picker__line--short" />
        </template>
      </span>

      <span class="skin-picker__meta">
        <span class="skin-picker__title">
          {{ preset.name }}
          <span class="skin-picker__tag">{{ preset.tag }}</span>
        </span>
        <span class="skin-picker__desc">{{ preset.description }}</span>
      </span>

      <el-icon v-if="modelValue === preset.id" class="skin-picker__check" :size="16">
        <Select />
      </el-icon>
    </button>
  </div>
</template>

<style scoped>
.skin-picker {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: var(--sp-3);
  width: min(100%, 720px);
}

.skin-picker__item {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: var(--sp-3);
  min-width: 0;
  padding: var(--sp-3);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--dur-fast) var(--ease-out, ease),
    box-shadow var(--dur-fast) var(--ease-out, ease),
    transform var(--dur-fast) var(--ease-out, ease);
}

.skin-picker__item:hover:not(:disabled) {
  transform: translateY(-2px);
  border-color: var(--brand-primary);
  box-shadow: var(--shadow-sm);
}

.skin-picker__item.is-active {
  border-color: var(--brand-primary);
  box-shadow: 0 0 0 2px var(--brand-primary-soft);
}

.skin-picker__item:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

/* 预览缩略图：左边是角色预设，右边是原生简洁 */
.skin-picker__preview {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 7px;
  height: 74px;
  padding: 10px 12px;
  overflow: hidden;
  border-radius: var(--r-sm);
}

.skin-picker__preview--aemeath {
  background:
    radial-gradient(80% 90% at 78% 24%, rgba(185, 140, 255, 0.4), transparent 70%),
    linear-gradient(120deg, #241632 0%, #10131f 68%, #0b1a24 100%);
}

.skin-picker__preview--aemeath img {
  position: absolute;
  right: 12px;
  bottom: 4px;
  width: 58px;
  height: 58px;
  object-fit: contain;
  image-rendering: pixelated;
  filter: drop-shadow(0 2px 6px rgba(255, 143, 196, 0.45));
}

.skin-picker__glow {
  position: absolute;
  left: -18px;
  top: -30px;
  width: 120px;
  height: 120px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255, 143, 196, 0.35), transparent 68%);
}

.skin-picker__crystal {
  position: absolute;
  left: 12px;
  bottom: 12px;
  width: 56px;
  height: 2px;
  background: linear-gradient(90deg, #ff8fc4, #b98cff 60%, transparent);
}

.skin-picker__preview--native {
  background: var(--bg-surface-2);
  border: 1px solid var(--border-light);
}

.skin-picker__preview--custom {
  background: var(--bg-surface-2);
  border: 1px dashed var(--border-strong);
}

.skin-picker__diy {
  position: absolute;
  right: 12px;
  top: 8px;
  font-family: var(--font-mono);
  font-size: 20px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--brand-primary);
  opacity: 0.55;
}

.skin-picker__swatch {
  width: 72px;
  height: 7px;
  border-radius: 3px;
  background: linear-gradient(90deg, var(--brand-primary), var(--brand-violet), var(--brand-cyan));
}

.skin-picker__bar {
  width: 62%;
  height: 7px;
  border-radius: 3px;
  background: var(--brand-primary);
  opacity: 0.75;
}

.skin-picker__line {
  width: 84%;
  height: 4px;
  border-radius: 2px;
  background: var(--bg-fill-strong);
}

.skin-picker__line--short {
  width: 52%;
}

.skin-picker__meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
  padding-right: 18px;
}

.skin-picker__title {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13.5px;
  font-weight: 650;
}

.skin-picker__tag {
  padding: 1px 6px;
  border-radius: var(--r-full);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  font-size: 10px;
  font-weight: 500;
  white-space: nowrap;
}

.skin-picker__desc {
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--text-muted);
}

.skin-picker__check {
  position: absolute;
  right: var(--sp-3);
  bottom: var(--sp-3);
  color: var(--brand-primary);
}

@media (max-width: 760px) {
  .skin-picker {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
