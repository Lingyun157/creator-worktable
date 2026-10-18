<script setup lang="ts">
/**
 * 命名模板输入组件：占位符快捷插入 + 实时预览（GET /settings/naming-preview）
 */
import { computed, ref, watch } from 'vue'
import { settingApi } from '@/api'
import type { NamingPreviewResult } from '@/types'

const props = withDefaults(
  defineProps<{
    modelValue: string
    /** 预览用的示例数据 */
    sampleTitle?: string
    sampleAuthor?: string
    sampleQuality?: string
    samplePlatform?: string
    disabled?: boolean
  }>(),
  {
    sampleTitle: '3分钟看懂量子纠缠',
    sampleAuthor: '科普小王',
    sampleQuality: '1080p',
    samplePlatform: 'bilibili',
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string): void
  (e: 'preview', result: NamingPreviewResult | null): void
}>()

/** 附录：命名模板占位符 */
const PLACEHOLDERS = [
  { key: '{title}', label: '标题' },
  { key: '{author}', label: '作者' },
  { key: '{quality}', label: '清晰度' },
  { key: '{platform}', label: '平台' },
  { key: '{date}', label: '日期' },
  { key: '{time}', label: '时间' },
  { key: '{index}', label: '合集序号' },
  { key: '{id}', label: '内容 ID' },
]

const inputRef = ref()
const preview = ref<NamingPreviewResult | null>(null)
const previewing = ref(false)

const value = computed({
  get: () => props.modelValue ?? '',
  set: (v: string) => emit('update:modelValue', v),
})

let timer: ReturnType<typeof setTimeout> | null = null

async function fetchPreview() {
  const template = value.value.trim()
  if (!template) {
    preview.value = null
    emit('preview', null)
    return
  }
  previewing.value = true
  try {
    const res = await settingApi.namingPreview({
      template,
      title: props.sampleTitle,
      author: props.sampleAuthor,
      quality: props.sampleQuality,
      platform: props.samplePlatform,
    })
    preview.value = res
    emit('preview', res)
  } catch {
    preview.value = null
    emit('preview', null)
  } finally {
    previewing.value = false
  }
}

watch(
  () => value.value,
  () => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => void fetchPreview(), 400)
  },
  { immediate: true },
)

/** 在当前光标处插入占位符 */
function insertPlaceholder(key: string) {
  const el = inputRef.value?.input as HTMLInputElement | undefined
  if (!el) {
    value.value = `${value.value}${key}`
    return
  }
  const start = el.selectionStart ?? value.value.length
  const end = el.selectionEnd ?? value.value.length
  const next = `${value.value.slice(0, start)}${key}${value.value.slice(end)}`
  value.value = next
  requestAnimationFrame(() => {
    el.focus()
    const pos = start + key.length
    el.setSelectionRange(pos, pos)
  })
}
</script>

<template>
  <div class="naming-template">
    <el-input
      ref="inputRef"
      v-model="value"
      :disabled="disabled"
      placeholder="{title}-{author}-{quality}"
      clearable
    >
      <template #prepend>
        <el-icon><EditPen /></el-icon>
      </template>
    </el-input>

    <div class="naming-template__chips">
      <button
        v-for="ph in PLACEHOLDERS"
        :key="ph.key"
        type="button"
        class="ph-chip"
        :disabled="disabled"
        :title="ph.label"
        @click="insertPlaceholder(ph.key)"
      >
        {{ ph.key }}
      </button>
    </div>

    <div class="naming-template__preview" :class="{ 'is-invalid': preview && !preview.valid }">
      <div class="naming-template__preview-label">
        <el-icon><View /></el-icon>
        <span>预览</span>
      </div>
      <div v-if="previewing" class="naming-template__preview-value text-muted">计算中…</div>
      <div v-else-if="preview" class="naming-template__preview-value mono ellipsis">
        {{ preview.filename }}
      </div>
      <div v-else class="naming-template__preview-value text-muted">输入模板后自动预览</div>
    </div>

    <div v-if="preview && !preview.valid" class="naming-template__warn">
      <el-icon><WarningFilled /></el-icon>
      <span>
        未知占位符：{{ preview.unknown_placeholders.join('、') }}
      </span>
    </div>
    <div
      v-else-if="preview && preview.illegal_chars_removed?.length"
      class="naming-template__hint"
    >
      已自动替换非法字符：{{ preview.illegal_chars_removed.join(' ') }}
    </div>
  </div>
</template>

<style scoped>
.naming-template {
  width: 100%;
}

.naming-template__chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: var(--sp-2);
}

.ph-chip {
  padding: 2px 9px;
  border: 1px solid var(--border-base);
  border-radius: var(--r-full);
  background: var(--bg-surface-2);
  color: var(--text-secondary);
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 11.5px;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}
.ph-chip:hover:not(:disabled) {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  transform: translateY(-1px);
}
.ph-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.naming-template__preview {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: var(--sp-3);
  padding: 9px 12px;
  border: 1px dashed var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  min-width: 0;
}
.naming-template__preview.is-invalid {
  border-color: var(--accent-rose);
  background: rgba(244, 63, 94, 0.06);
}

.naming-template__preview-label {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  font-size: 12px;
  color: var(--text-muted);
}

.naming-template__preview-value {
  flex: 1;
  min-width: 0;
  font-size: 13px;
  color: var(--text-primary);
}

.naming-template__warn,
.naming-template__hint {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: var(--sp-2);
  font-size: 12px;
}
.naming-template__warn {
  color: var(--accent-rose);
}
.naming-template__hint {
  color: var(--text-muted);
}
</style>
