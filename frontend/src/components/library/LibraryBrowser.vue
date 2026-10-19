<script setup lang="ts">
/**
 * 素材浏览区：分类树 + 筛选栏 + 网格/列表双视图 + 分页 + 批量操作条
 * 从 LibraryView 拆出，保持单文件可读性
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useLibraryStore } from '@/stores'
import { replayReveal } from '@/composables/useMotion'
import CategoryTree from '../CategoryTree.vue'
import EmptyState from '../EmptyState.vue'
import MaterialCard from '../MaterialCard.vue'
import BatchActionBar from '../BatchActionBar.vue'
import LibraryFilterBar from './LibraryFilterBar.vue'
import MaterialListTable from './MaterialListTable.vue'
import type { Material, EditorTarget } from '@/types'

const props = defineProps<{
  materials: Material[]
  loading: boolean
  loadError: boolean
  selectMode: boolean
  /** 当前结果集总体积 */
  totalSize: number
}>()

const emit = defineEmits<{
  (e: 'search'): void
  (e: 'preview', material: Material): void
  (e: 'edit', material: Material): void
  (e: 'delete', material: Material): void
  (e: 'open-folder', material: Material): void
  (e: 'copy-path', material: Material): void
  (e: 'export', material: Material, target: EditorTarget): void
  (e: 'filter-tag', name: string): void
  (e: 'batch-done'): void
  (e: 'exit-select'): void
  (e: 'go-import'): void
}>()

const router = useRouter()
const libraryStore = useLibraryStore()

/** 网格容器：数据变化时重播错峰入场 */
const gridRef = ref<HTMLElement>()

watch(
  () => props.materials,
  () => {
    if (libraryStore.viewMode !== 'grid') return
    nextTick(() => {
      if (gridRef.value) replayReveal(gridRef.value, { step: 45, max: 11 })
    })
  },
)

/** 本页是否已全选 */
const pageAllSelected = computed(
  () =>
    props.materials.length > 0 &&
    props.materials.every((m) => libraryStore.selectedIds.includes(m.id)),
)

function toggleSelect(material: Material) {
  libraryStore.toggleSelection(material.id)
}

function toggleSelectPage(checked: boolean) {
  libraryStore.syncPageSelection(props.materials, checked)
}

function clearFilters() {
  libraryStore.resetFilters()
  emit('search')
}
</script>

<template>
  <div class="library__layout">
    <aside class="library__side wt-card wt-reveal wt-reveal--left" v-reveal>
      <CategoryTree @changed="emit('search')" />
    </aside>

    <div class="library__main">
      <LibraryFilterBar class="wt-reveal wt-reveal--soft" v-reveal @search="emit('search')" @reset="emit('search')" />

      <!-- 工具条 -->
      <div class="library__toolbar wt-reveal wt-reveal--soft" v-reveal>
        <div class="library__toolbar-left">
          <span class="text-sm text-secondary">
            共 <strong class="text-primary-brand">{{ libraryStore.total }}</strong> 个素材
            <template v-if="totalSize">
              · {{ (totalSize / 1024 / 1024 / 1024).toFixed(2) }} GB
            </template>
          </span>
          <el-tag v-if="libraryStore.selectedCategory" size="small" effect="light">
            {{ libraryStore.selectedCategory.name }}
          </el-tag>
        </div>

        <div class="library__toolbar-right">
          <el-checkbox
            v-if="selectMode"
            :model-value="pageAllSelected"
            @change="(v: boolean | string | number) => toggleSelectPage(Boolean(v))"
          >
            全选本页
          </el-checkbox>
          <el-radio-group
            :model-value="libraryStore.viewMode"
            size="small"
            @update:model-value="
              (v: string | number | boolean | undefined) =>
                libraryStore.setViewMode(v as 'grid' | 'list')
            "
          >
            <el-radio-button value="grid">
              网格
            </el-radio-button>
            <el-radio-button value="list">
              列表
            </el-radio-button>
          </el-radio-group>
        </div>
      </div>

      <BatchActionBar
        :ids="libraryStore.selectedIds"
        @done="emit('batch-done')"
        @clear="emit('exit-select')"
      />

      <!-- 错误态 -->
      <EmptyState
        v-if="loadError"
        error
        title="素材加载失败"
        description="请确认后端服务 http://127.0.0.1:8000 已启动后重试。"
      >
        <el-button type="primary" @click="emit('search')">重新加载</el-button>
      </EmptyState>

      <!-- 空态：筛选无结果 -->
      <EmptyState
        v-else-if="!loading && materials.length === 0 && libraryStore.hasActiveFilters"
        title="没有匹配的素材"
        description="试试调整关键字或清除筛选条件。"
      >
        <el-button @click="clearFilters">清除筛选</el-button>
      </EmptyState>

      <!-- 空态：分类为空 -->
      <EmptyState
        v-else-if="!loading && materials.length === 0"
        title="这个分类下还没有素材"
        description="从「视频下载」获取素材，或导入本地已有的视频 / 音频 / 图片文件。"
      >
        <el-button type="primary" @click="router.push('/download')">去下载</el-button>
        <el-button @click="emit('go-import')">导入本地素材</el-button>
      </EmptyState>

      <!-- 网格视图 -->
      <div
        v-else-if="libraryStore.viewMode === 'grid'"
        v-loading="loading"
        v-reveal-group
        ref="gridRef"
        class="library__grid wt-grid-auto"
      >
        <div
          v-for="(m, i) in materials"
          :key="m.id"
          class="wt-reveal grid-cell"
          v-reveal
          :style="{ '--reveal-delay': `${Math.min(i, 11) * 45}ms` }"
        >
          <MaterialCard
            :material="m"
            :selectable="selectMode"
            :selected="libraryStore.isSelected(m.id)"
            @preview="emit('preview', $event)"
            @edit="emit('edit', $event)"
            @delete="emit('delete', $event)"
            @open-folder="emit('open-folder', $event)"
            @copy-path="emit('copy-path', $event)"
            @export="(mat, target) => emit('export', mat, target)"
            @toggle-select="toggleSelect"
            @filter-tag="emit('filter-tag', $event)"
          />
        </div>
      </div>

      <!-- 列表视图 -->
      <div v-else class="library__table-wrap wt-card">
        <MaterialListTable
          :materials="materials"
          :loading="loading"
          :selected-ids="libraryStore.selectedIds"
          @preview="emit('preview', $event)"
          @edit="emit('edit', $event)"
          @delete="emit('delete', $event)"
          @open-folder="emit('open-folder', $event)"
          @copy-path="emit('copy-path', $event)"
          @export="(mat, target) => emit('export', mat, target)"
          @selection-change="libraryStore.setSelection"
          @filter-tag="emit('filter-tag', $event)"
        />
      </div>

      <!-- 分页 -->
      <div v-if="libraryStore.total > 0" class="library__pager">
        <el-pagination
          :current-page="libraryStore.page"
          :page-size="libraryStore.pageSize"
          :total="libraryStore.total"
          :page-sizes="[12, 24, 48, 96]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="(p: number) => { libraryStore.page = p; emit('search') }"
          @size-change="(s: number) => { libraryStore.pageSize = s; libraryStore.page = 1; emit('search') }"
        />
      </div>
    </div>
  </div>
</template>

<style scoped src="./LibraryBrowser.css"></style>
