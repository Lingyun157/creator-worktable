<script setup lang="ts">
/**
 * 素材库列表视图（表格）：与网格视图共用同一批数据与操作
 */
import { materialApi } from '@/api'
import { MEDIA_TYPE_LABELS, MATERIAL_STATUS_LABELS, PLATFORM_LABELS } from '@/types/common'
import type { EditorTarget, Material } from '@/types'
import { formatBytes, formatDateTime, formatDuration, maskPath } from '@/utils/format'

defineProps<{
  materials: Material[]
  loading?: boolean
  selectedIds: number[]
}>()

const emit = defineEmits<{
  (e: 'preview', material: Material): void
  (e: 'edit', material: Material): void
  (e: 'delete', material: Material): void
  (e: 'open-folder', material: Material): void
  (e: 'copy-path', material: Material): void
  (e: 'export', material: Material, target: EditorTarget): void
  (e: 'selection-change', ids: number[]): void
  (e: 'filter-tag', tagName: string): void
}>()

function onSelectionChange(rows: Material[]) {
  emit('selection-change', rows.map((r) => r.id))
}

/* el-table 插槽 row 为 any，这里统一收口为强类型取值函数 */
function mediaTypeLabel(row: Material): string {
  return MEDIA_TYPE_LABELS[row.media_type] ?? String(row.media_type)
}

function platformLabel(row: Material): string {
  return PLATFORM_LABELS[row.platform] ?? String(row.platform)
}

function statusLabel(row: Material): string {
  return MATERIAL_STATUS_LABELS[row.status] ?? String(row.status)
}

function statusTagType(row: Material): 'success' | 'warning' | 'danger' {
  if (row.status === 'ready') return 'success'
  if (row.status === 'missing') return 'danger'
  return 'warning'
}

function onMenu(command: string, m: Material) {
  switch (command) {
    case 'path':
      emit('copy-path', m)
      break
    case 'folder':
      emit('open-folder', m)
      break
    case 'jianying':
      emit('export', m, 'jianying')
      break
    case 'premiere':
      emit('export', m, 'premiere')
      break
    case 'edit':
      emit('edit', m)
      break
    case 'delete':
      emit('delete', m)
      break
  }
}
</script>

<template>
  <el-table
    class="wt-table"
    :data="materials"
    :row-key="(row: Material) => row.id"
    v-loading="loading"
    stripe
    height="100%"
    size="default"
    @selection-change="onSelectionChange"
  >
    <el-table-column type="selection" width="42" reserve-selection />

    <el-table-column label="素材" min-width="260">
      <template #default="{ row }">
        <div class="ml-title">
          <div class="ml-title__thumb">
            <img :src="materialApi.thumbnailUrl(row.id, 120, 68)" alt="" loading="lazy" />
          </div>
          <div class="ml-title__main">
            <div class="ml-title__name ellipsis" :title="row.title">{{ row.title }}</div>
            <div class="ml-title__sub ellipsis" :title="row.file_path">
              {{ maskPath(row.file_path) }}
            </div>
          </div>
        </div>
      </template>
    </el-table-column>

    <el-table-column label="类型" width="82">
      <template #default="{ row }">
        <span class="text-sm">{{ mediaTypeLabel(row) }}</span>
      </template>
    </el-table-column>

    <el-table-column label="平台" width="82">
      <template #default="{ row }">
        <span class="text-sm">{{ platformLabel(row) }}</span>
      </template>
    </el-table-column>

    <el-table-column label="分类" width="120">
      <template #default="{ row }">
        <span class="text-sm text-secondary ellipsis">{{ row.category_name || '未分类' }}</span>
      </template>
    </el-table-column>

    <el-table-column label="标签" min-width="150">
      <template #default="{ row }">
        <div v-if="row.tags?.length" class="ml-tags">
          <button
            v-for="t in row.tags.slice(0, 2)"
            :key="t.id"
            type="button"
            class="mini-tag"
            :style="{ '--tag-color': t.color }"
            @click="emit('filter-tag', t.name)"
          >
            {{ t.name }}
          </button>
          <span v-if="row.tags.length > 2" class="text-xs text-muted">
            +{{ row.tags.length - 2 }}
          </span>
        </div>
        <span v-else class="text-xs text-muted">—</span>
      </template>
    </el-table-column>

    <el-table-column label="时长" width="82" align="right">
      <template #default="{ row }">
        <span class="mono text-xs">{{ formatDuration(row.duration) }}</span>
      </template>
    </el-table-column>

    <el-table-column label="体积" width="94" align="right">
      <template #default="{ row }">
        <span class="mono text-xs">{{ formatBytes(row.file_size) }}</span>
      </template>
    </el-table-column>

    <el-table-column label="入库时间" width="150">
      <template #default="{ row }">
        <span class="text-xs text-secondary">{{ formatDateTime(row.created_at) }}</span>
      </template>
    </el-table-column>

    <el-table-column label="状态" width="96">
      <template #default="{ row }">
        <el-tag
          size="small"
          effect="light"
          :type="statusTagType(row)"
        >
          {{ statusLabel(row) }}
        </el-tag>
        <el-tag v-if="row.is_duplicate" size="small" type="warning" effect="plain" class="ml-1">
          重复
        </el-tag>
      </template>
    </el-table-column>

    <el-table-column label="操作" width="150" fixed="right">
      <template #default="{ row }">
        <div class="ml-actions">
          <el-tooltip content="预览" placement="top" :show-after="300">
            <el-button size="small" @click="emit('preview', row)">
              <el-icon><VideoPlay /></el-icon>
            </el-button>
          </el-tooltip>
          <el-tooltip content="编辑" placement="top" :show-after="300">
            <el-button size="small" @click="emit('edit', row)">
              <el-icon><EditPen /></el-icon>
            </el-button>
          </el-tooltip>
          <el-dropdown trigger="click" @command="(c: string) => onMenu(c, row)">
            <el-button size="small">
              <el-icon><MoreFilled /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="folder">
                  <el-icon><FolderOpened /></el-icon>打开文件夹
                </el-dropdown-item>
                <el-dropdown-item command="path">
                  <el-icon><CopyDocument /></el-icon>复制路径
                </el-dropdown-item>
                <el-dropdown-item command="jianying" divided>
                  <el-icon><MagicStick /></el-icon>导入剪映
                </el-dropdown-item>
                <el-dropdown-item command="premiere">
                  <el-icon><Film /></el-icon>导入 Premiere
                </el-dropdown-item>
                <el-dropdown-item command="delete" divided>
                  <span class="text-rose"><el-icon><Delete /></el-icon>删除</span>
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </template>
    </el-table-column>
  </el-table>
</template>

<style scoped>
.ml-title {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  min-width: 0;
}

.ml-title__thumb {
  flex-shrink: 0;
  width: 54px;
  height: 31px;
  border-radius: var(--r-sm);
  overflow: hidden;
  background: var(--bg-sunken);
}
.ml-title__thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.ml-title__main {
  min-width: 0;
}

.ml-title__name {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
}

.ml-title__sub {
  font-size: 11px;
  color: var(--text-muted);
  margin-top: 1px;
}

.ml-tags {
  display: flex;
  align-items: center;
  gap: 4px;
}

.mini-tag {
  padding: 1px 7px;
  border: 1px solid color-mix(in srgb, var(--tag-color, #4c7df9) 30%, transparent);
  border-radius: var(--r-full);
  background: color-mix(in srgb, var(--tag-color, #4c7df9) 10%, transparent);
  color: var(--tag-color, #4c7df9);
  font-size: 11px;
  font-family: inherit;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}
.mini-tag:hover {
  background: color-mix(in srgb, var(--tag-color, #4c7df9) 20%, transparent);
}

.ml-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.ml-actions :deep(.el-button) {
  margin-left: 0;
}
</style>
