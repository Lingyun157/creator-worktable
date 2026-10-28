<script setup lang="ts">
/**
 * 素材选择抽屉：供创作工具（格式转换 / 截取 / 音视频分离 / 压缩 / 时长统计…）挑选素材
 * 支持单选与多选两种模式
 */
import { computed, ref, watch } from 'vue'
import { materialApi } from '@/api'
import { MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { Material, MediaType } from '@/types'
import { formatBytes, formatDuration } from '@/utils/format'
import { debounce } from '@/utils'
import EmptyState from './EmptyState.vue'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    /** 单选 / 多选 */
    multiple?: boolean
    /** 最多可选数量 */
    max?: number
    /** 限定素材类型 */
    mediaTypes?: MediaType[]
    /** 已选中的素材（回显） */
    selected?: Material[]
    title?: string
  }>(),
  {
    multiple: true,
    max: 50,
    mediaTypes: () => [],
    selected: () => [],
    title: '选择素材',
  },
)

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'confirm', materials: Material[]): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v),
})

const items = ref<Material[]>([])
const loading = ref(false)
const error = ref(false)
const keyword = ref('')
const typeFilter = ref<MediaType | ''>('')
const page = ref(1)
const pageSize = ref(20)
const total = ref(0)
const picked = ref<Material[]>([])

const pickedIds = computed(() => new Set(picked.value.map((m) => m.id)))

async function fetchList() {
  loading.value = true
  error.value = false
  try {
    const res = await materialApi.list({
      page: page.value,
      page_size: pageSize.value,
      keyword: keyword.value.trim() || undefined,
      media_type: (typeFilter.value || props.mediaTypes.length
        ? typeFilter.value
          ? [typeFilter.value]
          : props.mediaTypes
        : undefined) as MediaType[] | undefined,
      sort_by: 'created_at',
      order: 'desc',
      status: 'ready',
    })
    items.value = res.items ?? []
    total.value = res.total ?? 0
  } catch {
    error.value = true
    items.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

const searchNow = debounce(() => {
  page.value = 1
  void fetchList()
}, 400)

watch(keyword, () => searchNow())
watch(typeFilter, () => {
  page.value = 1
  void fetchList()
})

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      picked.value = [...props.selected]
      page.value = 1
      keyword.value = ''
      void fetchList()
    }
  },
)

function toggle(m: Material) {
  if (!props.multiple) {
    picked.value = [m]
    return
  }
  const set = new Set(picked.value.map((x) => x.id))
  if (set.has(m.id)) {
    picked.value = picked.value.filter((x) => x.id !== m.id)
  } else {
    if (props.max > 0 && picked.value.length >= props.max) return
    picked.value = [...picked.value, m]
  }
}

function clearPicked() {
  picked.value = []
}

function confirm() {
  emit('confirm', [...picked.value])
  visible.value = false
}

const overLimit = computed(() => props.max > 0 && picked.value.length >= props.max)
</script>

<template>
  <!--
    append-to-body 是必需的：该抽屉常常在 el-dialog（工具表单）内部被唤起，
    而 .el-dialog 上的 backdrop-filter 会为后代 position:fixed 元素创建包含块，
    导致抽屉被「关」在弹窗区域里——宽度被压、高度超出后底部按钮直接看不见。
    传送到 body 后才是真正的视口级右侧抽屉。
  -->
  <el-drawer v-model="visible" :title="title" size="620px" append-to-body destroy-on-close>
    <div class="picker">
      <div class="picker__toolbar">
        <el-input
          v-model="keyword"
          placeholder="搜索标题 / 作者 / 标签"
          clearable
          class="picker__search"
        />
        <el-select v-model="typeFilter" placeholder="全部类型" clearable style="width: 130px">
          <el-option
            v-for="t in (['video', 'audio', 'image'] as MediaType[])"
            :key="t"
            :label="MEDIA_TYPE_LABELS[t]"
            :value="t"
          />
        </el-select>
      </div>

      <div class="picker__selection">
        <span class="text-xs text-muted">
          已选 <strong class="text-primary-brand">{{ picked.length }}</strong>
          <template v-if="max > 0"> / {{ max }}</template> 项
        </span>
        <el-button v-if="picked.length" size="small" text type="primary" @click="clearPicked">
          清空
        </el-button>
      </div>

      <div v-loading="loading" class="picker__list wt-scroll">
        <EmptyState
          v-if="error"
          size="small"
          error
          title="素材加载失败"
          description="请确认后端服务已启动"
        >
          <el-button size="small" @click="fetchList">重试</el-button>
        </EmptyState>

        <EmptyState
          v-else-if="!loading && items.length === 0"
          size="small"
          title="暂无可用素材"
          description="先到「视频下载」或素材库导入素材后再使用工具"
        />

        <button
          v-for="m in items"
          :key="m.id"
          type="button"
          class="picker-item"
          :class="{ 'is-picked': pickedIds.has(m.id) }"
          @click="toggle(m)"
        >
          <el-checkbox
            :model-value="pickedIds.has(m.id)"
            :disabled="!pickedIds.has(m.id) && overLimit"
            @click.stop
            @change="toggle(m)"
          />
          <div class="picker-item__thumb">
            <img :src="materialApi.thumbnailUrl(m.id, 160, 90)" alt="" loading="lazy" />
          </div>
          <div class="picker-item__main">
            <div class="picker-item__title ellipsis" :title="m.title">{{ m.title }}</div>
            <div class="picker-item__meta">
              <span>{{ MEDIA_TYPE_LABELS[m.media_type] }}</span>
              <span>{{ PLATFORM_LABELS[m.platform] }}</span>
              <span>{{ formatDuration(m.duration) }}</span>
              <span>{{ formatBytes(m.file_size) }}</span>
            </div>
          </div>
        </button>
      </div>

      <div class="picker__pager">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :total="total"
          :page-sizes="[20, 50, 100]"
          layout="total, prev, pager, next"
          small
          background
          @current-change="fetchList"
        />
      </div>
    </div>

    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="picked.length === 0" @click="confirm">
        确定选择（{{ picked.length }}）
      </el-button>
    </template>
  </el-drawer>
</template>

<style scoped>
.picker {
  display: flex;
  flex-direction: column;
  height: 100%;
  gap: var(--sp-3);
}

.picker__toolbar {
  display: flex;
  gap: var(--sp-2);
}
.picker__search {
  flex: 1;
}

.picker__selection {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: var(--sp-2);
  border-bottom: 1px solid var(--border-light);
}

.picker__list {
  flex: 1;
  min-height: 200px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.picker-item {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  width: 100%;
  padding: var(--sp-2) var(--sp-3);
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: var(--bg-surface);
  font-family: inherit;
  text-align: left;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}
.picker-item:hover {
  border-color: var(--brand-primary-fade);
  background: var(--bg-hover);
}
.picker-item.is-picked {
  border-color: var(--brand-primary);
  background: var(--brand-primary-soft);
}

.picker-item__thumb {
  flex-shrink: 0;
  width: 64px;
  height: 36px;
  border-radius: var(--r-sm);
  overflow: hidden;
  background: var(--bg-sunken);
}
.picker-item__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.picker-item__main {
  flex: 1;
  min-width: 0;
}

.picker-item__title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.picker-item__meta {
  display: flex;
  gap: var(--sp-3);
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--text-muted);
}

.picker__pager {
  display: flex;
  justify-content: center;
  padding-top: var(--sp-2);
  border-top: 1px solid var(--border-light);
}
</style>
