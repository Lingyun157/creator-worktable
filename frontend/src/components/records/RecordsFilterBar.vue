<script setup lang="ts">
/**
 * 下载记录筛选栏：关键字（防抖）/ 状态多选 / 平台 / 类型 / 日期范围 / 排序
 *
 * 筛选状态由 RecordsTable 持有，这里通过 v-model 双向绑定；
 * 任一条件变化后 emit('search')，由父级回到第 1 页重新查询。
 */
import { onUnmounted } from 'vue'
import { debounce } from '@/utils'
import {
  TASK_STATUS_LABELS,
  type MediaType,
  type Platform,
  type SortOrder,
  type TaskStatus,
} from '@/types'

/** 排序字段 */
type SortBy = 'created_at' | 'finished_at' | 'file_size' | 'title'

/** 状态多选项（API.md 2.6 全量枚举） */
const STATUS_OPTIONS: TaskStatus[] = [
  'pending',
  'queued',
  'running',
  'paused',
  'success',
  'failed',
  'canceled',
]

defineProps<{
  /** 是否存在生效的筛选条件（决定"重置"按钮是否可用） */
  hasFilters: boolean
}>()

const emit = defineEmits<{
  /** 筛选条件变化：父级回到第 1 页重新查询 */
  (e: 'search'): void
  /** 恢复默认筛选（不触发请求，由父级决定何时查询） */
  (e: 'reset'): void
}>()

const keyword = defineModel<string>('keyword', { required: true })
const statusFilter = defineModel<TaskStatus[]>('statusFilter', { required: true })
const platformFilter = defineModel<Platform | ''>('platformFilter', { required: true })
const mediaTypeFilter = defineModel<MediaType | ''>('mediaTypeFilter', { required: true })
const dateRange = defineModel<[string, string] | null>('dateRange', { required: true })
const sortBy = defineModel<SortBy>('sortBy', { required: true })
const order = defineModel<SortOrder>('order', { required: true })

function statusLabel(s: TaskStatus): string {
  return TASK_STATUS_LABELS[s] ?? s
}

/** 关键字输入防抖，避免逐字请求 */
const onKeywordInput = debounce(() => emit('search'), 400)

onUnmounted(() => {
  onKeywordInput.cancel()
})
</script>

<template>
  <div class="wt-card__header filters">
    <el-input
      v-model="keyword"
      class="filters__keyword"
      placeholder="搜索标题 / 作者 / 链接"
      clearable
      @input="onKeywordInput()"
      @clear="emit('search')"
    >
      <template #prefix>
        <el-icon><Search /></el-icon>
      </template>
    </el-input>

    <el-select
      v-model="statusFilter"
      class="filters__item"
      multiple
      collapse-tags
      collapse-tags-tooltip
      placeholder="全部状态"
      @change="emit('search')"
    >
      <el-option v-for="s in STATUS_OPTIONS" :key="s" :label="statusLabel(s)" :value="s" />
    </el-select>

    <el-select
      v-model="platformFilter"
      class="filters__item"
      clearable
      placeholder="全部平台"
      @change="emit('search')"
    >
      <el-option label="B站" value="bilibili" />
      <el-option label="抖音" value="douyin" />
      <el-option label="本地" value="local" />
    </el-select>

    <el-select
      v-model="mediaTypeFilter"
      class="filters__item"
      clearable
      placeholder="全部类型"
      @change="emit('search')"
    >
      <el-option label="视频" value="video" />
      <el-option label="音频" value="audio" />
      <el-option label="图片" value="image" />
    </el-select>

    <el-date-picker
      v-model="dateRange"
      class="filters__date"
      type="daterange"
      value-format="YYYY-MM-DD"
      range-separator="至"
      start-placeholder="开始日期"
      end-placeholder="结束日期"
      @change="emit('search')"
    />

    <el-select v-model="sortBy" class="filters__sort" placeholder="排序字段" @change="emit('search')">
      <el-option label="按创建时间" value="created_at" />
      <el-option label="按完成时间" value="finished_at" />
      <el-option label="按体积" value="file_size" />
      <el-option label="按标题" value="title" />
    </el-select>

    <el-select v-model="order" class="filters__order" placeholder="顺序" @change="emit('search')">
      <el-option label="倒序" value="desc" />
      <el-option label="正序" value="asc" />
    </el-select>

    <el-button :disabled="!hasFilters" @click="emit('reset')">
      <el-icon><RefreshLeft /></el-icon>
      重置
    </el-button>
  </div>
</template>

<style scoped src="./RecordsFilterBar.css"></style>
