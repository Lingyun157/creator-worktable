<script setup lang="ts">
/**
 * 备份默认项 + 立即备份 + 最近备份记录（API.md 附录 backup.* / 第十四章）
 */
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { backupApi, categoryApi } from '@/api'
import type { AppSettings, BackupRecord, BackupScope, Category } from '@/types'
import { formatBytes, formatDateTime, maskPath } from '@/utils/format'
import { notifyError, notifySuccess } from '@/api/http'
import EmptyState from '@/components/EmptyState.vue'
import PathInput from '@/components/PathInput.vue'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

const SCOPE_LABELS: Record<BackupScope, string> = {
  all: '全部素材',
  categories: '指定分类',
  materials: '指定素材',
}

const STATUS_LABELS: Record<string, string> = {
  pending: '等待中',
  queued: '排队中',
  running: '进行中',
  success: '已完成',
  failed: '失败',
  canceled: '已取消',
}

const FORMAT_LABELS: Record<string, string> = { zip: 'ZIP 压缩包', copy: '目录复制' }

/* ---------------- 备份记录 ---------------- */

const records = ref<BackupRecord[]>([])
const listLoading = ref(false)
const listFailed = ref(false)

async function loadRecords() {
  listLoading.value = true
  try {
    const res = await backupApi.list({ page: 1, page_size: 8 })
    records.value = res.items ?? []
    listFailed.value = false
  } catch {
    records.value = []
    listFailed.value = true
  } finally {
    listLoading.value = false
  }
}

async function openFolder(row: BackupRecord) {
  try {
    const res = await backupApi.openFolder(row.id)
    notifySuccess(`已打开：${maskPath(res.path)}`)
  } catch (e) {
    notifyError((e as Error).message)
  }
}

async function removeRecord(row: BackupRecord) {
  try {
    await ElMessageBox.confirm(
      `将删除备份记录 #${row.id}（${maskPath(row.target_path)}），备份文件本身保留。`,
      '删除备份记录',
      { type: 'warning', confirmButtonText: '删除记录', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await backupApi.remove(row.id, false)
    notifySuccess('备份记录已删除')
    await loadRecords()
  } catch (e) {
    notifyError((e as Error).message)
  }
}

/* ---------------- 立即备份 ---------------- */

const scope = ref<BackupScope>('all')
const categoryIds = ref<number[]>([])
const categories = ref<Array<{ id: number; name: string }>>([])
const creating = ref(false)

function collect(list: Category[], depth = 0, out: Array<{ id: number; name: string }> = []) {
  for (const item of list) {
    out.push({ id: item.id, name: `${'　'.repeat(depth)}${item.name}` })
    if (item.children?.length) collect(item.children, depth + 1, out)
  }
  return out
}

async function createBackup() {
  if (scope.value === 'categories' && categoryIds.value.length === 0) {
    ElMessage({ message: '请先选择至少一个分类', type: 'warning', duration: 2200 })
    return
  }
  creating.value = true
  try {
    const res = await backupApi.create({
      scope: scope.value,
      category_ids: scope.value === 'categories' ? categoryIds.value : [],
      target_path: props.model['backup.default_target'] || undefined,
      format: props.model['backup.format'],
      include_meta: true,
      skip_duplicate: true,
    })
    notifySuccess(`备份任务已创建（约 ${res.estimated_files} 个文件）`)
    await loadRecords()
  } catch (e) {
    notifyError((e as Error).message)
  } finally {
    creating.value = false
  }
}

onMounted(async () => {
  await loadRecords()
  try {
    const res = await categoryApi.list(false, false)
    categories.value = collect(res.items ?? [])
  } catch {
    categories.value = []
  }
})
</script>

<template>
  <SettingsSection
    id="backup"
    title="备份"
    icon="Box"
    description="素材库打包备份的默认输出位置与格式，也可以立即发起一次备份。"
  >
    <template #actions>
      <el-button size="small" :loading="listLoading" @click="loadRecords">刷新记录</el-button>
    </template>

    <SettingField label="默认备份目录" tip="API.md 附录：backup.default_target">
      <PathInput
        v-model="model['backup.default_target']"
        mode="directory"
        :disabled="disabled"
        placeholder="留空则使用用户文档下的「创作工作台备份」"
      />
    </SettingField>

    <SettingField label="备份格式" hint="ZIP 便于存档与传输；目录复制可保留原始文件与目录结构。">
      <el-radio-group v-model="model['backup.format']" :disabled="disabled">
        <el-radio-button value="zip">ZIP 压缩包</el-radio-button>
        <el-radio-button value="copy">目录复制</el-radio-button>
      </el-radio-group>
    </SettingField>

    <div class="backup-now">
      <div class="backup-now__head">
        <span class="backup-now__title">立即备份</span>
        <span class="text-xs text-muted">
          异步任务，可在任务中心查看进度；备份期间请勿搬移素材文件。
        </span>
      </div>

      <div class="backup-now__row">
        <el-select v-model="scope" :disabled="disabled || creating" class="ctrl-md">
          <el-option label="全部素材" value="all" />
          <el-option label="指定分类" value="categories" />
        </el-select>

        <el-select
          v-if="scope === 'categories'"
          v-model="categoryIds"
          multiple
          collapse-tags
          collapse-tags-tooltip
          :disabled="disabled || creating"
          placeholder="选择要备份的分类"
          class="ctrl-md"
        >
          <el-option v-for="item in categories" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>

        <el-button type="primary" :loading="creating" :disabled="disabled" @click="createBackup">
          开始备份
        </el-button>
      </div>

      <p class="backup-now__hint">
        当前格式：{{ FORMAT_LABELS[model['backup.format']] ?? model['backup.format'] }} ·
        输出目录：{{ model['backup.default_target'] || '默认备份目录' }} ·
        附带 metadata.json
      </p>
      <p class="text-xs text-muted">
        按素材批量备份请在「素材库」中勾选素材后使用批量备份入口。
      </p>
    </div>

    <div class="backup-list">
      <div class="backup-list__title">最近备份</div>

      <el-skeleton v-if="listLoading && !records.length" :rows="3" animated />

      <EmptyState
        v-else-if="!records.length"
        size="small"
        :error="listFailed"
        icon="Box"
        :title="listFailed ? '备份记录加载失败' : '暂无备份记录'"
        :description="listFailed ? '后端服务可能未启动，稍后重试。' : '点击上方「开始备份」创建第一份备份。'"
      />

      <el-table v-else :data="records" class="wt-table" size="small" stripe>
        <el-table-column label="创建时间" min-width="150">
          <template #default="{ row }">{{ formatDateTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="范围" width="100">
          <template #default="{ row }">{{ SCOPE_LABELS[row.scope as BackupScope] ?? row.scope }}</template>
        </el-table-column>
        <el-table-column label="格式" width="90">
          <template #default="{ row }">
            {{ row.format === 'zip' ? 'ZIP' : '复制' }}
          </template>
        </el-table-column>
        <el-table-column label="文件数" width="84" align="right">
          <template #default="{ row }">{{ row.file_count }}</template>
        </el-table-column>
        <el-table-column label="体积" width="100" align="right">
          <template #default="{ row }">{{ formatBytes(row.compressed_size || row.total_size) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="96">
          <template #default="{ row }">
            <el-tag
              size="small"
              effect="plain"
              :type="row.status === 'success' ? 'success' : row.status === 'failed' ? 'danger' : 'info'"
            >
              {{ STATUS_LABELS[row.status] ?? row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" align="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openFolder(row)">打开文件夹</el-button>
            <el-button link type="danger" size="small" @click="removeRecord(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </SettingsSection>
</template>

<style scoped>
.backup-now {
  margin-top: var(--sp-4);
  padding: var(--sp-4);
  border: 1px dashed var(--border-strong);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.backup-now__head {
  display: flex;
  align-items: baseline;
  gap: var(--sp-3);
  flex-wrap: wrap;
}

.backup-now__title {
  font-size: 13.5px;
  font-weight: 600;
}

.backup-now__row {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  flex-wrap: wrap;
  margin-top: var(--sp-3);
}

.backup-now__hint {
  margin-top: var(--sp-2);
  font-size: 12px;
  color: var(--text-muted);
}

.backup-list {
  margin-top: var(--sp-5);
  padding-top: var(--sp-4);
  border-top: 1px solid var(--border-light);
}

.backup-list__title {
  margin-bottom: var(--sp-3);
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.ctrl-md {
  width: 220px;
  max-width: 100%;
}
</style>
