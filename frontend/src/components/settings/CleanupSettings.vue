<script setup lang="ts">
/**
 * 数据清理（API.md 15.6 POST /settings/cleanup）
 * 安全约定：先 dry_run 预演，真实清理必须二次确认，绝不默认执行。
 */
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { settingApi } from '@/api'
import type { CleanupResult, CleanupTarget } from '@/types'
import { formatBytes } from '@/utils/format'
import { notifyError, notifySuccess } from '@/api/http'
import EmptyState from '@/components/EmptyState.vue'
import SettingsSection from './SettingsSection.vue'

const TARGETS: Array<{ value: CleanupTarget; label: string; description: string }> = [
  { value: 'temp', label: '临时文件', description: '下载中的分片与未完成的临时产物' },
  { value: 'cache', label: '缓存文件', description: '缩略图、封面与解析结果缓存' },
  { value: 'orphan_db', label: '无效库记录', description: '数据库有记录但物理文件已不存在' },
  { value: 'missing_files', label: '丢失素材', description: '已标记为「文件丢失」的素材记录' },
  { value: 'duplicates', label: '重复素材', description: '查重分组中被判定为副本的文件' },
  { value: 'old_tasks', label: '历史任务', description: '超出保留天数的任务与下载记录' },
]

const targets = ref<CleanupTarget[]>(['temp', 'cache'])
const preview = ref<CleanupResult | null>(null)
const executed = ref<CleanupResult | null>(null)
const dryRunning = ref(false)
const running = ref(false)

const labelOf = (target: CleanupTarget) =>
  TARGETS.find((t) => t.value === target)?.label ?? target

const canRun = computed(() => Boolean(preview.value?.dry_run))

async function dryRun() {
  if (!targets.value.length) {
    ElMessage({ message: '请至少选择一个清理目标', type: 'warning', duration: 2200 })
    return
  }
  dryRunning.value = true
  executed.value = null
  try {
    preview.value = await settingApi.cleanup({ targets: [...targets.value], dry_run: true })
  } catch (e) {
    preview.value = null
    notifyError((e as Error).message)
  } finally {
    dryRunning.value = false
  }
}

async function execute() {
  if (!preview.value) return
  try {
    await ElMessageBox.confirm(
      `将永久删除以下内容：共 ${preview.value.total_count} 项、约 ${formatBytes(preview.value.total_bytes)}。\n此操作不可恢复，确定继续吗？`,
      '确认执行清理',
      {
        type: 'warning',
        confirmButtonText: '确认清理',
        cancelButtonText: '取消',
        confirmButtonClass: 'el-button--danger',
      },
    )
  } catch {
    return
  }

  running.value = true
  try {
    const res = await settingApi.cleanup({ targets: [...targets.value], dry_run: false })
    executed.value = res
    preview.value = null
    notifySuccess(`清理完成：${res.total_count} 项，释放 ${formatBytes(res.total_bytes)}`)
  } catch (e) {
    notifyError((e as Error).message)
  } finally {
    running.value = false
  }
}

function onTargetsChange() {
  preview.value = null
}
</script>

<template>
  <SettingsSection
    id="cleanup"
    title="数据清理"
    icon="Delete"
    description="先预演查看将清理的内容，确认无误后再执行；真实清理不可恢复。"
  >
    <div class="cleanup-targets">
      <el-checkbox-group v-model="targets" :disabled="dryRunning || running" @change="onTargetsChange">
        <div v-for="item in TARGETS" :key="item.value" class="cleanup-item">
          <el-checkbox :value="item.value">
            <span class="cleanup-item__label">{{ item.label }}</span>
          </el-checkbox>
          <span class="cleanup-item__desc">{{ item.description }}</span>
        </div>
      </el-checkbox-group>
    </div>

    <div class="cleanup-actions">
      <el-button :loading="dryRunning" :disabled="running" @click="dryRun">预演清理</el-button>
      <el-button
        type="danger"
        :loading="running"
        :disabled="!canRun || dryRunning"
        @click="execute"
      >
        确认执行清理
      </el-button>
      <span class="text-xs text-muted">
        「预演」只统计不会删除任何文件；执行清理前会再次确认。
      </span>
    </div>

    <el-alert
      v-if="executed"
      class="mt-3"
      type="success"
      show-icon
      :closable="false"
      :title="`清理完成：${executed.total_count} 项`"
      :description="`已释放 ${formatBytes(executed.total_bytes)}，可重新预演查看剩余可清理内容。`"
    />

    <div v-if="preview" class="cleanup-preview">
      <div class="cleanup-preview__head">
        <span class="cleanup-preview__title">预演结果</span>
        <span class="text-xs text-muted">以下内容尚未删除</span>
      </div>

      <el-table :data="preview.items" class="wt-table" size="small" stripe>
        <el-table-column label="清理目标" min-width="140">
          <template #default="{ row }">{{ labelOf(row.target) }}</template>
        </el-table-column>
        <el-table-column label="数量" width="90" align="right">
          <template #default="{ row }">{{ row.count }}</template>
        </el-table-column>
        <el-table-column label="预计释放" width="120" align="right">
          <template #default="{ row }">{{ formatBytes(row.bytes) }}</template>
        </el-table-column>
        <el-table-column label="说明" min-width="220">
          <template #default="{ row }">
            <span class="text-muted">{{ row.description }}</span>
          </template>
        </el-table-column>
      </el-table>

      <div class="cleanup-preview__total">
        <span>合计 {{ preview.total_count }} 项</span>
        <span class="cleanup-preview__bytes">可释放 {{ formatBytes(preview.total_bytes) }}</span>
      </div>
    </div>

    <EmptyState
      v-else-if="!executed"
      size="small"
      icon="MagicStick"
      title="尚未预演"
      description="选择清理目标后点击「预演清理」，这里会列出将被清理的数量与体积。"
    />
  </SettingsSection>
</template>

<style scoped>
.cleanup-targets {
  display: grid;
  gap: var(--sp-2);
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
}

.cleanup-targets :deep(.el-checkbox-group) {
  display: contents;
}

.cleanup-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: var(--sp-3) var(--sp-4);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.cleanup-item__label {
  font-size: 13px;
  font-weight: 500;
}

.cleanup-item__desc {
  padding-left: 24px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-muted);
}

.cleanup-actions {
  display: flex;
  align-items: center;
  gap: var(--sp-3);
  flex-wrap: wrap;
  margin-top: var(--sp-4);
}

.cleanup-preview {
  margin-top: var(--sp-4);
  padding-top: var(--sp-4);
  border-top: 1px solid var(--border-light);
}

.cleanup-preview__head {
  display: flex;
  align-items: baseline;
  gap: var(--sp-3);
  margin-bottom: var(--sp-3);
}

.cleanup-preview__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
}

.cleanup-preview__total {
  display: flex;
  justify-content: flex-end;
  gap: var(--sp-5);
  margin-top: var(--sp-3);
  font-size: 13px;
  color: var(--text-secondary);
}

.cleanup-preview__bytes {
  font-weight: 600;
  color: var(--accent-amber);
}
</style>
