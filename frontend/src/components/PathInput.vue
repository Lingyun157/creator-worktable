<script setup lang="ts">
/**
 * 路径输入框：内置浏览按钮（调后端弹出系统选择框）与拖拽支持。
 * mode: directory 选目录 / file 选文件
 * 默认插槽可追加额外按钮（如「校验」）。
 */
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { systemApi } from '@/api'
import { resolveDroppedPath } from '@/utils'

const props = defineProps<{
  modelValue: string
  mode?: 'directory' | 'file'
  disabled?: boolean
  placeholder?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
}>()

const picking = ref(false)
const isDragging = ref(false)

async function pick() {
  picking.value = true
  try {
    const res = await systemApi.pickPath(props.mode ?? 'directory', props.modelValue || undefined)
    if (!res.canceled && res.paths?.[0]) {
      emit('update:modelValue', res.paths[0])
    }
  } finally {
    picking.value = false
  }
}

function handleDragOver(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = true
}

function handleDragLeave(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false
}

function handleDrop(e: DragEvent) {
  e.preventDefault()
  e.stopPropagation()
  isDragging.value = false

  const found = resolveDroppedPath(e)
  if (found) {
    emit('update:modelValue', found)
    return
  }

  ElMessage({ message: '浏览器限制无法直接读取路径，已为你打开系统选择框', type: 'info' })
  void pick()
}
</script>

<template>
  <div
    class="path-input"
    :class="{ 'is-dragging': isDragging, 'is-disabled': disabled }"
    @dragover="handleDragOver"
    @dragleave="handleDragLeave"
    @drop="handleDrop"
  >
    <el-input
      :model-value="modelValue"
      :disabled="disabled"
      :placeholder="placeholder"
      clearable
      @update:model-value="emit('update:modelValue', $event)"
    >
      <template #prepend>
        <el-icon><component :is="mode === 'file' ? 'Document' : 'FolderOpened'" /></el-icon>
      </template>
    </el-input>
    <el-button :loading="picking" :disabled="disabled" @click="pick">
      <el-icon><Search /></el-icon>
      <span>浏览</span>
    </el-button>
    <slot />
  </div>
</template>

<style scoped>
.path-input {
  display: flex;
  align-items: stretch;
  gap: var(--sp-2);
  padding: 4px;
  border: 1.5px dashed transparent;
  border-radius: var(--r-md);
  background: transparent;
  transition: all var(--dur-fast) var(--ease-out);
}
.path-input:hover {
  border-color: var(--border-base);
}
.path-input.is-dragging {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}
.path-input.is-disabled {
  opacity: 0.6;
}
.path-input .el-input {
  flex: 1;
  min-width: 0;
}
.path-input .el-button {
  flex-shrink: 0;
}
</style>
