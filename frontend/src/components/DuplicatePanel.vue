<script setup lang="ts">
/**
 * 查重面板：重复分组展示 + 手动合并 + 一键清理（API.md 第十章）
 * 一键清理默认 dry_run 预演，确认后才真正执行
 */
import { computed, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { dedupApi, materialApi } from '@/api'
import { notifySuccess } from '@/api/http'
import { useTaskStore } from '@/stores'
import EmptyState from './EmptyState.vue'
import CleanupPreviewDialog from './CleanupPreviewDialog.vue'
import { formatBytes, formatDateTime } from '@/utils/format'
import type { DupStrategy, DuplicateGroup, DedupCleanResult } from '@/types'

const emit = defineEmits<{
  (e: 'changed'): void
}>()

const taskStore = useTaskStore()

const loading = ref(false)
const scanning = ref(false)
const merging = ref(false)
const cleaning = ref(false)
const loadError = ref(false)
const groups = ref<DuplicateGroup[]>([])
const totalWasted = ref(0)
const total = ref(0)
const strategy = ref<DupStrategy>('keep_highest_quality')

/** 每组当前选择的保留项与移除项 */
const keepMap = ref<Record<string, number>>({})
const removeMap = ref<Record<string, number[]>>({})

/** 清理预演结果 */
const previewVisible = ref(false)
const preview = ref<DedupCleanResult | null>(null)

const STRATEGIES: Array<{ value: DupStrategy; label: string; hint: string }> = [
  { value: 'keep_highest_quality', label: '保留最高清晰度', hint: '优先保留分辨率最高的素材' },
  { value: 'keep_largest', label: '保留体积最大', hint: '优先保留文件体积最大的素材' },
  { value: 'keep_earliest', label: '保留最早入库', hint: '优先保留最早导入的素材' },
]

const currentStrategyHint = computed(
  () => STRATEGIES.find((s) => s.value === strategy.value)?.hint ?? '',
)

async function fetchList() {
  loading.value = true
  loadError.value = false
  try {
    const res = await dedupApi.list({ page: 1, page_size: 20, strategy: strategy.value })
    groups.value = res.items ?? []
    totalWasted.value = res.total_wasted_bytes ?? 0
    total.value = res.total ?? 0

    // 初始化每组的选择：保留推荐项，其余默认勾选为待移除
    const keep: Record<string, number> = {}
    const remove: Record<string, number[]> = {}
    for (const g of groups.value) {
      const recommended =
        g.materials.find((m) => m.recommended_keep)?.id ?? g.recommended_keep_id ?? g.materials[0]?.id
      keep[g.group_id] = recommended
      remove[g.group_id] = g.materials.filter((m) => m.id !== recommended).map((m) => m.id)
    }
    keepMap.value = keep
    removeMap.value = remove
  } catch {
    loadError.value = true
    groups.value = []
  } finally {
    loading.value = false
  }
}

function setKeep(group: DuplicateGroup, id: number) {
  keepMap.value = { ...keepMap.value, [group.group_id]: id }
  // 被选为保留项的素材自动从移除列表移除
  removeMap.value = {
    ...removeMap.value,
    [group.group_id]: (removeMap.value[group.group_id] ?? []).filter((x) => x !== id),
  }
}

function toggleRemove(group: DuplicateGroup, id: number, checked: boolean) {
  const set = new Set(removeMap.value[group.group_id] ?? [])
  if (checked) {
    if (keepMap.value[group.group_id] === id) return
    set.add(id)
  } else {
    set.delete(id)
  }
  removeMap.value = { ...removeMap.value, [group.group_id]: Array.from(set) }
}

/** 触发重复检测（异步任务） */
async function startScan() {
  scanning.value = true
  try {
    const res = await dedupApi.scan({ scope: 'all' })
    taskStore.subscribe([res.task_id])
    notifySuccess('重复检测已开始，进度可在右上角任务面板查看')
    // 检测完成后自动刷新
    const stop = watch(
      () => taskStore.terminalRevision,
      () => {
        const task = taskStore.getTask(res.task_id)
        if (task && ['success', 'failed'].includes(task.status)) {
          stop()
          scanning.value = false
          void fetchList()
          emit('changed')
        }
      },
    )
  } catch {
    scanning.value = false
  }
}

/** 合并单个分组 */
async function mergeGroup(group: DuplicateGroup) {
  const keepId = keepMap.value[group.group_id]
  const removeIds = removeMap.value[group.group_id] ?? []
  if (!keepId || removeIds.length === 0) {
    ElMessage({ message: '请先选择要保留的素材与要移除的重复素材', type: 'warning' })
    return
  }

  let deleteFiles = false
  try {
    await ElMessageBox.confirm(
      `将保留 1 个素材，移除 ${removeIds.length} 个重复素材（预计释放 ${formatBytes(group.wasted_bytes)}）。是否同时删除磁盘上的重复文件？`,
      '合并重复素材',
      {
        type: 'warning',
        confirmButtonText: '同时删除文件',
        cancelButtonText: '仅移除记录',
        distinguishCancelAndClose: true,
      },
    )
    deleteFiles = true
  } catch (action) {
    if (action === 'close') return
  }

  merging.value = true
  try {
    const res = await dedupApi.merge({
      keep_id: keepId,
      remove_ids: removeIds,
      delete_files: deleteFiles,
      merge_tags: true,
    })
    notifySuccess(
      `已移除 ${res.removed_count} 个重复素材，释放 ${formatBytes(res.freed_bytes)}`,
    )
    await fetchList()
    emit('changed')
  } finally {
    merging.value = false
  }
}

/** 一键清理：先 dry_run 预演 */
async function startClean() {
  cleaning.value = true
  try {
    const res = await dedupApi.clean({
      strategy: strategy.value,
      scope: 'all',
      delete_files: true,
      dry_run: true,
    })
    preview.value = res
    previewVisible.value = true
  } finally {
    cleaning.value = false
  }
}

/** 确认执行真正的清理 */
async function confirmClean() {
  try {
    await ElMessageBox.confirm(
      `即将真正删除 ${preview.value?.will_remove ?? 0} 个重复文件，预计释放 ${formatBytes(
        preview.value?.will_free_bytes ?? 0,
      )}。此操作不可恢复！`,
      '确认执行清理',
      { type: 'error', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }

  cleaning.value = true
  try {
    const res = await dedupApi.clean({
      strategy: strategy.value,
      scope: 'all',
      delete_files: true,
      dry_run: false,
    })
    notifySuccess(`清理完成，已释放 ${formatBytes(res.will_free_bytes ?? 0)}`)
    previewVisible.value = false
    await fetchList()
    emit('changed')
  } finally {
    cleaning.value = false
  }
}

async function rerunPreview() {
  previewVisible.value = false
  await startClean()
}

watch(strategy, () => void fetchList())

defineExpose({ refresh: fetchList })

// 首次挂载由父组件在切到「查重」页签时调用 fetchList
</script>

<template>
  <div class="dedup">
    <!-- 工具条 -->
    <div class="dedup__toolbar wt-card">
      <div class="dedup__toolbar-left">
        <div class="dedup__stat">
          <span class="dedup__stat-value">{{ total }}</span>
          <span class="dedup__stat-label">重复分组</span>
        </div>
        <div class="dedup__divider" />
        <div class="dedup__stat">
          <span class="dedup__stat-value text-amber">{{ formatBytes(totalWasted) }}</span>
          <span class="dedup__stat-label">可释放空间</span>
        </div>
      </div>

      <div class="dedup__toolbar-right">
        <el-select v-model="strategy" style="width: 190px" size="default">
          <el-option v-for="s in STRATEGIES" :key="s.value" :label="s.label" :value="s.value" />
        </el-select>
        <el-button :loading="scanning" @click="startScan">
          <el-icon><Search /></el-icon>重新检测
        </el-button>
        <el-button
          type="primary"
          :loading="cleaning"
          :disabled="groups.length === 0"
          @click="startClean"
        >
          <el-icon><Delete /></el-icon>一键清理
        </el-button>
      </div>
    </div>

    <p class="dedup__hint text-xs text-muted">
      当前策略：{{ currentStrategyHint }}。一键清理会先预演，不会直接删除文件。
    </p>

    <!-- 列表 -->
    <div v-loading="loading" class="dedup__list">
      <EmptyState
        v-if="loadError"
        error
        icon="WarningFilled"
        title="重复素材加载失败"
        description="请确认后端服务已启动"
      >
        <el-button size="small" @click="fetchList">重试</el-button>
      </EmptyState>

      <EmptyState
        v-else-if="!loading && groups.length === 0"
        icon="CircleCheck"
        title="没有检测到重复素材"
        description="点击「重新检测」按文件指纹扫描素材库，查找内容重复的文件"
      >
        <el-button size="small" type="primary" :loading="scanning" @click="startScan">
          开始检测
        </el-button>
      </EmptyState>

      <div v-for="group in groups" :key="group.group_id" class="dedup-group wt-card">
        <div class="dedup-group__head">
          <div class="dedup-group__title">
            <el-icon><Files /></el-icon>
            <span>{{ group.count }} 个重复素材</span>
            <el-tag size="small" type="warning" effect="light" class="ml-2">
              可释放 {{ formatBytes(group.wasted_bytes) }}
            </el-tag>
          </div>
          <el-button
            type="primary"
            size="small"
            :loading="merging"
            :disabled="(removeMap[group.group_id] ?? []).length === 0"
            @click="mergeGroup(group)"
          >
            合并此组
          </el-button>
        </div>

        <div class="dedup-group__body">
          <div
            v-for="m in group.materials"
            :key="m.id"
            class="dedup-item"
            :class="{
              'is-keep': keepMap[group.group_id] === m.id,
              'is-remove': (removeMap[group.group_id] ?? []).includes(m.id),
            }"
          >
            <el-radio
              :model-value="keepMap[group.group_id]"
              :value="m.id"
              @change="setKeep(group, m.id)"
            >
              <span class="text-xs">保留</span>
            </el-radio>

            <el-checkbox
              :model-value="(removeMap[group.group_id] ?? []).includes(m.id)"
              :disabled="keepMap[group.group_id] === m.id"
              @change="(v: boolean | string | number) => toggleRemove(group, m.id, Boolean(v))"
            />

            <div class="dedup-item__thumb">
              <img :src="materialApi.thumbnailUrl(m.id, 120, 68)" alt="" loading="lazy" />
            </div>

            <div class="dedup-item__main">
              <div class="dedup-item__title ellipsis" :title="m.title">{{ m.title }}</div>
              <div class="dedup-item__meta">
                <span v-if="m.quality">{{ m.quality }}</span>
                <span v-if="m.width && m.height">{{ m.width }}×{{ m.height }}</span>
                <span>{{ formatBytes(m.file_size) }}</span>
                <span>{{ formatDateTime(m.created_at) }}</span>
              </div>
            </div>

            <el-tag v-if="m.recommended_keep" size="small" type="success" effect="light">
              推荐保留
            </el-tag>
          </div>
        </div>
      </div>
    </div>

    <!-- 清理预演弹窗 -->
    <CleanupPreviewDialog
      v-model="previewVisible"
      :preview="preview"
      :cleaning="cleaning"
      @confirm="confirmClean"
      @repreview="rerunPreview"
    />
  </div>
</template>

<style scoped src="./DuplicatePanel.css"></style>
