<script setup lang="ts">
/**
 * 全局拖放导入层：在应用任意位置拖入文件，松手即打开「添加素材」抽屉。
 *
 * 已经自带拖放区的组件（FileDropZone / PathInput）用 data-dropzone 标记，
 * 本层不接管，避免重复上传；纯文本、链接拖动也不会触发。
 */
import { onMounted, onUnmounted, ref } from 'vue'
import { useImportStore } from '@/stores'
import { collectDroppedFiles } from '@/utils/upload'

const importStore = useImportStore()
const active = ref(false)
let depth = 0

function hasFiles(e: DragEvent): boolean {
  return Array.from(e.dataTransfer?.types ?? []).includes('Files')
}

function isLocalZone(e: DragEvent): boolean {
  const target = e.target as HTMLElement | null
  return Boolean(target?.closest?.('[data-dropzone]'))
}

function onDragEnter(e: DragEvent) {
  if (!hasFiles(e) || isLocalZone(e)) return
  e.preventDefault()
  depth += 1
  active.value = true
}

function onDragOver(e: DragEvent) {
  if (!hasFiles(e) || isLocalZone(e)) return
  e.preventDefault()
  if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy'
}

function onDragLeave(e: DragEvent) {
  if (!hasFiles(e)) return
  depth = Math.max(0, depth - 1)
  if (depth === 0) active.value = false
}

async function onDrop(e: DragEvent) {
  if (!hasFiles(e) || isLocalZone(e)) return
  e.preventDefault()
  depth = 0
  active.value = false
  const files = await collectDroppedFiles(e)
  if (files.length) importStore.open(files)
}

function reset() {
  depth = 0
  active.value = false
}

onMounted(() => {
  window.addEventListener('dragenter', onDragEnter)
  window.addEventListener('dragover', onDragOver)
  window.addEventListener('dragleave', onDragLeave)
  window.addEventListener('drop', onDrop)
  window.addEventListener('dragend', reset)
})

onUnmounted(() => {
  window.removeEventListener('dragenter', onDragEnter)
  window.removeEventListener('dragover', onDragOver)
  window.removeEventListener('dragleave', onDragLeave)
  window.removeEventListener('drop', onDrop)
  window.removeEventListener('dragend', reset)
})
</script>

<template>
  <Teleport to="body">
    <div v-if="active" class="global-drop" aria-hidden="true">
      <div class="global-drop__inner">
        <svg viewBox="0 0 24 24" width="46" height="46" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 16V4m0 0L8 8m4-4 4 4" />
          <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
        </svg>
        <strong>松手即可添加到素材库</strong>
        <span>支持文件与整个文件夹，上传后自动解析媒体信息</span>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.global-drop {
  position: fixed;
  inset: 0;
  z-index: 3000;
  display: grid;
  place-items: center;
  pointer-events: none;
  background: color-mix(in srgb, var(--bg-surface) 72%, transparent);
  backdrop-filter: blur(2px);
}

.global-drop__inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  padding: var(--sp-7) var(--sp-9);
  border: 2px dashed var(--brand-primary);
  border-radius: var(--r-xl);
  background: var(--bg-surface-2);
  color: var(--brand-primary);
  box-shadow: var(--shadow-lg);
}

.global-drop__inner strong {
  font-size: 17px;
  color: var(--text-primary);
}

.global-drop__inner span {
  font-size: 12px;
  color: var(--text-muted);
}
</style>
