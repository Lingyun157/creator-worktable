<script setup lang="ts">
/**
 * 标签多选组件：支持从热门标签中选择，也支持直接输入新标签（后端自动创建）
 * v-model 为标签名数组（对应 PATCH /materials、POST /downloads 的 tags 字段）
 */
import { computed, onMounted, ref } from 'vue'
import { tagApi } from '@/api'
import type { Tag } from '@/types'

const props = withDefaults(
  defineProps<{
    modelValue: string[]
    placeholder?: string
    /** 是否在加载时拉取热门标签 */
    autoLoad?: boolean
    /** 最多可选数量（0 表示不限） */
    max?: number
    disabled?: boolean
    size?: 'small' | 'default' | 'large'
  }>(),
  { placeholder: '选择或输入标签', autoLoad: true, max: 0, disabled: false, size: 'default' },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: string[]): void
}>()

const options = ref<Tag[]>([])
const loadingTags = ref(false)

const selected = computed({
  get: () => props.modelValue ?? [],
  set: (v: string[]) => emit('update:modelValue', v),
})

/** 选项列表：热门标签 + 已选但不在列表中的自定义标签 */
const tagOptions = computed(() => {
  const known = new Set(options.value.map((t) => t.name))
  const extra = selected.value.filter((name) => !known.has(name))
  return [
    ...options.value.map((t) => ({ name: t.name, color: t.color, count: t.use_count ?? 0 })),
    ...extra.map((name) => ({ name, color: 'var(--brand-primary)', count: 0 })),
  ]
})

function colorOf(name: string): string {
  return tagOptions.value.find((t) => t.name === name)?.color ?? 'var(--brand-primary)'
}

async function loadTags() {
  loadingTags.value = true
  try {
    const res = await tagApi.hot(60)
    options.value = res.items ?? []
  } catch {
    options.value = []
  } finally {
    loadingTags.value = false
  }
}

/** 超出上限时截断并提示 */
function onChange(value: string[]) {
  if (props.max > 0 && value.length > props.max) {
    selected.value = value.slice(0, props.max)
    return
  }
  selected.value = value
}

onMounted(() => {
  if (props.autoLoad) void loadTags()
})

defineExpose({ reload: loadTags })
</script>

<template>
  <el-select
    v-model="selected"
    multiple
    filterable
    allow-create
    clearable
    default-first-option
    collapse-tags
    collapse-tags-tooltip
    :max-collapse-tags="6"
    :reserve-keyword="false"
    :loading="loadingTags"
    :disabled="disabled"
    :size="size"
    :placeholder="placeholder"
    class="tag-select"
    @change="onChange"
  >
    <el-option v-for="tag in tagOptions" :key="tag.name" :label="tag.name" :value="tag.name">
      <span class="tag-option">
        <span class="tag-option__dot" :style="{ background: colorOf(tag.name) }" />
        <span class="tag-option__name">{{ tag.name }}</span>
        <span v-if="tag.count" class="tag-option__count">{{ tag.count }}</span>
      </span>
    </el-option>

    <template #empty>
      <div class="tag-select__empty">直接输入即可新建标签</div>
    </template>
  </el-select>
</template>

<style scoped>
.tag-select {
  width: 100%;
}

.tag-option {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
}

.tag-option__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}

.tag-option__name {
  flex: 1;
}

.tag-option__count {
  font-size: 11px;
  color: var(--text-muted);
  font-variant-numeric: tabular-nums;
}

.tag-select__empty {
  padding: var(--sp-3);
  text-align: center;
  font-size: 12.5px;
  color: var(--text-muted);
}
</style>
