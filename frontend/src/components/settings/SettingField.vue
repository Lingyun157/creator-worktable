<script setup lang="ts">
/** 设置项行：左侧标签 + 右侧控件，统一间距与说明排版 */
defineProps<{
  label: string
  /** 控件下方的补充说明 */
  hint?: string
  /** 标签后的问号悬浮提示 */
  tip?: string
}>()
</script>

<template>
  <div class="setting-field">
    <div class="setting-field__label">
      <span>{{ label }}</span>
      <el-tooltip v-if="tip" :content="tip" placement="top">
        <el-icon class="setting-field__tip"><QuestionFilled /></el-icon>
      </el-tooltip>
    </div>

    <div class="setting-field__control">
      <slot />
      <p v-if="hint" class="setting-field__hint">{{ hint }}</p>
      <slot name="extra" />
    </div>
  </div>
</template>

<style scoped>
.setting-field {
  display: grid;
  grid-template-columns: 166px minmax(0, 1fr);
  gap: var(--sp-2) var(--sp-5);
  padding: var(--sp-3) 0;
  align-items: start;
}

.setting-field + .setting-field {
  border-top: 1px dashed var(--border-light);
}

.setting-field__label {
  display: flex;
  align-items: center;
  gap: 5px;
  padding-top: 8px;
  font-size: 13px;
  font-weight: 500;
  color: var(--text-secondary);
}

.setting-field__tip {
  font-size: 13px;
  color: var(--text-muted);
  cursor: help;
}

.setting-field__control {
  display: flex;
  flex-direction: column;
  gap: var(--sp-2);
  min-width: 0;
}

.setting-field__hint {
  font-size: 12px;
  line-height: 1.6;
  color: var(--text-muted);
}

@media (max-width: 760px) {
  .setting-field {
    grid-template-columns: 1fr;
  }
  .setting-field__label {
    padding-top: 0;
  }
}
</style>
