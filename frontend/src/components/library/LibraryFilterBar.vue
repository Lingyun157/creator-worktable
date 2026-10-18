<script setup lang="ts">
/**
 * 素材库筛选栏：关键字（防抖）/ 标签多选 / 类型 / 平台 / 时间 / 时长 / 排序
 */
import { computed, ref, watch } from 'vue'
import { useLibraryStore } from '@/stores'
import { MATERIAL_STATUS_LABELS, MEDIA_TYPE_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { MaterialStatus, MediaType, Platform, SortOrder } from '@/types/common'
import { debounce } from '@/utils'
import { formatDuration } from '@/utils/format'

const emit = defineEmits<{
  (e: 'search'): void
  (e: 'reset'): void
}>()

const libraryStore = useLibraryStore()

const advancedOpen = ref(false)
const dateRange = ref<[string, string] | null>(null)

const keyword = computed({
  get: () => libraryStore.keyword,
  set: (v: string) => {
    libraryStore.keyword = v
  },
})

const searchNow = debounce(() => {
  libraryStore.page = 1
  emit('search')
}, 400)

watch(keyword, () => searchNow())

/** 标签选项：热门标签 */
const tagOptions = computed(() => libraryStore.tags)

const mediaTypeOptions = Object.entries(MEDIA_TYPE_LABELS) as Array<[MediaType, string]>
const platformOptions = (Object.entries(PLATFORM_LABELS) as Array<[Platform, string]>).filter(
  ([value]) => value !== 'local',
)
const statusOptions = Object.entries(MATERIAL_STATUS_LABELS) as Array<[MaterialStatus, string]>

const SORT_OPTIONS = [
  { value: 'created_at', label: '入库时间' },
  { value: 'downloaded_at', label: '下载时间' },
  { value: 'title', label: '标题' },
  { value: 'file_size', label: '文件体积' },
  { value: 'duration', label: '时长' },
]

/** 生效的筛选条件（用于渲染可移除的 chip） */
const activeChips = computed(() => {
  const chips: Array<{ key: string; label: string; clear: () => void }> = []
  if (libraryStore.selectedTagIds.length) {
    for (const id of libraryStore.selectedTagIds) {
      const tag = libraryStore.tags.find((t) => t.id === id)
      chips.push({
        key: `tag-${id}`,
        label: `标签：${tag?.name ?? id}`,
        clear: () => libraryStore.toggleTag(id),
      })
    }
  }
  for (const t of libraryStore.mediaTypes) {
    chips.push({
      key: `mt-${t}`,
      label: `类型：${MEDIA_TYPE_LABELS[t]}`,
      clear: () => {
        libraryStore.mediaTypes = libraryStore.mediaTypes.filter((x) => x !== t)
      },
    })
  }
  for (const p of libraryStore.platforms) {
    chips.push({
      key: `pf-${p}`,
      label: `平台：${PLATFORM_LABELS[p]}`,
      clear: () => {
        libraryStore.platforms = libraryStore.platforms.filter((x) => x !== p)
      },
    })
  }
  if (libraryStore.author) {
    chips.push({
      key: 'author',
      label: `作者：${libraryStore.author}`,
      clear: () => {
        libraryStore.author = ''
      },
    })
  }
  if (libraryStore.minDuration !== null || libraryStore.maxDuration !== null) {
    chips.push({
      key: 'duration',
      label: `时长：${formatDuration(libraryStore.minDuration)} ~ ${formatDuration(libraryStore.maxDuration)}`,
      clear: () => {
        libraryStore.minDuration = null
        libraryStore.maxDuration = null
      },
    })
  }
  if (libraryStore.startDate || libraryStore.endDate) {
    chips.push({
      key: 'date',
      label: `时间：${libraryStore.startDate || '不限'} ~ ${libraryStore.endDate || '不限'}`,
      clear: () => {
        libraryStore.startDate = ''
        libraryStore.endDate = ''
        dateRange.value = null
      },
    })
  }
  if (libraryStore.statusFilter) {
    chips.push({
      key: 'status',
      label: `状态：${MATERIAL_STATUS_LABELS[libraryStore.statusFilter]}`,
      clear: () => {
        libraryStore.statusFilter = ''
      },
    })
  }
  if (libraryStore.onlyDuplicate) {
    chips.push({
      key: 'dup',
      label: '仅看重复素材',
      clear: () => {
        libraryStore.onlyDuplicate = false
      },
    })
  }
  return chips
})

function onFilterChange() {
  libraryStore.page = 1
  emit('search')
}

// el-select 多选变更后立即查询
watch(() => [libraryStore.selectedTagIds, libraryStore.mediaTypes, libraryStore.platforms, libraryStore.statusFilter], onFilterChange, {
  deep: true,
})

watch(dateRange, (range) => {
  libraryStore.startDate = range?.[0] ?? ''
  libraryStore.endDate = range?.[1] ?? ''
  onFilterChange()
})

watch([() => libraryStore.sortBy, () => libraryStore.order], onFilterChange)

function resetAll() {
  libraryStore.resetFilters()
  dateRange.value = null
  emit('reset')
  emit('search')
}
</script>

<template>
  <div class="filter-bar wt-card">
    <!-- 第一行：搜索 + 主要筛选 -->
    <div class="filter-bar__main">
      <el-input
        v-model="keyword"
        class="filter-bar__search"
        placeholder="搜索标题 / 作者 / 备注 / 标签"
        clearable
      >
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>

      <el-select
        v-model="libraryStore.selectedTagIds"
        multiple
        collapse-tags
        collapse-tags-tooltip
        :max-collapse-tags="2"
        clearable
        placeholder="标签（多选为同时满足）"
        style="width: 220px"
      >
        <el-option
          v-for="tag in tagOptions"
          :key="tag.id"
          :label="tag.name"
          :value="tag.id"
        >
          <span class="filter-opt">
            <span class="filter-opt__dot" :style="{ background: tag.color }" />
            {{ tag.name }}
            <span v-if="tag.use_count" class="text-xs text-muted">{{ tag.use_count }}</span>
          </span>
        </el-option>
      </el-select>

      <el-select
        v-model="libraryStore.mediaTypes"
        multiple
        collapse-tags
        clearable
        placeholder="素材类型"
        style="width: 150px"
      >
        <el-option v-for="[v, l] in mediaTypeOptions" :key="v" :label="l" :value="v" />
      </el-select>

      <el-select
        v-model="libraryStore.platforms"
        multiple
        collapse-tags
        clearable
        placeholder="平台"
        style="width: 140px"
      >
        <el-option v-for="[v, l] in platformOptions" :key="v" :label="l" :value="v" />
      </el-select>

      <el-select v-model="libraryStore.sortBy" style="width: 132px">
        <el-option v-for="s in SORT_OPTIONS" :key="s.value" :label="`按${s.label}`" :value="s.value" />
      </el-select>

      <el-select
        v-model="libraryStore.statusFilter"
        clearable
        placeholder="文件状态"
        style="width: 124px"
      >
        <el-option
          v-for="[v, l] in statusOptions"
          :key="v"
          :label="l"
          :value="v"
        />
      </el-select>

      <el-radio-group
        :model-value="libraryStore.order"
        size="default"
        @update:model-value="(v: string | number | boolean | undefined) => (libraryStore.order = v as SortOrder)"
      >
        <el-radio-button value="desc">
          <el-icon><SortDown /></el-icon>
        </el-radio-button>
        <el-radio-button value="asc">
          <el-icon><SortUp /></el-icon>
        </el-radio-button>
      </el-radio-group>

      <el-button text @click="advancedOpen = !advancedOpen">
        <el-icon><Filter /></el-icon>
        {{ advancedOpen ? '收起' : '高级筛选' }}
      </el-button>
    </div>

    <!-- 第二行：高级筛选 -->
    <transition name="fade-slide">
      <div v-if="advancedOpen" class="filter-bar__advanced">
        <div class="filter-field">
          <label>入库时间</label>
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            style="width: 250px"
          />
        </div>

        <div class="filter-field">
          <label>时长区间（秒）</label>
          <div class="flex gap-2 items-center">
            <el-input-number
              v-model="libraryStore.minDuration"
              :min="0"
              :controls="false"
              placeholder="最短"
              style="width: 88px"
              @change="onFilterChange"
            />
            <span class="text-muted">~</span>
            <el-input-number
              v-model="libraryStore.maxDuration"
              :min="0"
              :controls="false"
              placeholder="最长"
              style="width: 88px"
              @change="onFilterChange"
            />
          </div>
        </div>

        <div class="filter-field">
          <label>其它</label>
          <div class="flex gap-4 items-center">
            <el-checkbox
              v-model="libraryStore.includeSubcategory"
              @change="onFilterChange"
            >
              包含子分类素材
            </el-checkbox>
            <el-checkbox v-model="libraryStore.onlyDuplicate" @change="onFilterChange">
              仅看重复素材
            </el-checkbox>
          </div>
        </div>
      </div>
    </transition>

    <!-- 生效条件 -->
    <div v-if="activeChips.length" class="filter-bar__chips">
      <span class="text-xs text-muted">已生效：</span>
      <el-tag
        v-for="chip in activeChips"
        :key="chip.key"
        size="small"
        closable
        effect="light"
        @close="chip.clear(); onFilterChange()"
      >
        {{ chip.label }}
      </el-tag>
      <el-button size="small" text type="primary" @click="resetAll">全部清除</el-button>
    </div>
  </div>
</template>

<style scoped>
.filter-bar {
  padding: var(--sp-4);
  margin-bottom: var(--sp-4);
}

.filter-bar__main {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
}

.filter-bar__search {
  flex: 1;
  min-width: 220px;
}

.filter-opt {
  display: flex;
  align-items: center;
  gap: 6px;
}
.filter-opt__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.filter-bar__advanced {
  display: flex;
  align-items: flex-end;
  gap: var(--sp-6);
  flex-wrap: wrap;
  margin-top: var(--sp-4);
  padding-top: var(--sp-4);
  border-top: 1px dashed var(--border-light);
}

.filter-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.filter-field > label {
  font-size: 12px;
  font-weight: 500;
  color: var(--text-secondary);
}

.filter-bar__chips {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
  margin-top: var(--sp-3);
  padding-top: var(--sp-3);
  border-top: 1px dashed var(--border-light);
}
</style>
