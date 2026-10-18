<script setup lang="ts">
/**
 * 免责声明（API.md 5.4-5.5 / compliance.*）
 */
import { computed, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { useSettingStore } from '@/stores'
import { formatDateTime } from '@/utils/format'
import { notifyError } from '@/api/http'
import EmptyState from '@/components/EmptyState.vue'
import SettingsSection from './SettingsSection.vue'

const settingStore = useSettingStore()
const loading = ref(false)
const accepting = ref(false)

const disclaimer = computed(() => settingStore.disclaimer)
const accepted = computed(
  () =>
    disclaimer.value?.accepted ??
    Boolean(settingStore.settings['compliance.disclaimer_accepted']),
)

async function load() {
  loading.value = true
  try {
    await settingStore.loadDisclaimer()
  } finally {
    loading.value = false
  }
}

async function accept() {
  const version = disclaimer.value?.version ?? '1.0'
  try {
    await ElMessageBox.confirm(
      '确认后表示你已阅读并同意上述声明：素材版权归原作者所有，本工具仅供个人学习与创作参考。',
      '确认接受使用声明',
      { type: 'warning', confirmButtonText: '我已阅读并同意', cancelButtonText: '再看看' },
    )
  } catch {
    return
  }
  accepting.value = true
  try {
    await settingStore.acceptDisclaimer(version)
  } catch (e) {
    notifyError((e as Error).message)
  } finally {
    accepting.value = false
  }
}

onMounted(() => {
  if (!settingStore.disclaimer) void load()
})
</script>

<template>
  <SettingsSection
    id="disclaimer"
    title="免责声明"
    icon="Document"
    description="首次启动必须确认的版权提示，确认记录仅保存在本地。"
  >
    <template #actions>
      <el-tag v-if="accepted" size="small" type="success" effect="plain">已接受</el-tag>
      <el-tag v-else size="small" type="warning" effect="plain">待确认</el-tag>
    </template>

    <el-skeleton v-if="loading && !disclaimer" :rows="3" animated />

    <EmptyState
      v-else-if="!disclaimer"
      size="small"
      error
      icon="Document"
      title="声明内容加载失败"
      description="无法获取免责声明内容，请确认后端服务已启动后重试。"
    >
      <el-button type="primary" size="small" @click="load">重新加载</el-button>
    </EmptyState>

    <template v-else>
      <div class="disclaimer-head">
        <span class="disclaimer-title">{{ disclaimer.title }}</span>
        <span class="text-xs text-muted">版本 {{ disclaimer.version }}</span>
      </div>

      <div class="disclaimer-content wt-scroll">{{ disclaimer.content }}</div>

      <div class="disclaimer-foot">
        <span class="text-xs text-muted">
          {{ disclaimer.accepted ? `确认时间：${formatDateTime(disclaimer.accepted_at)}` : '尚未确认' }}
        </span>
        <el-button
          v-if="!disclaimer.accepted"
          type="primary"
          size="small"
          :loading="accepting"
          @click="accept"
        >
          确认接受
        </el-button>
      </div>
    </template>
  </SettingsSection>
</template>

<style scoped>
.disclaimer-head {
  display: flex;
  align-items: baseline;
  gap: var(--sp-3);
}

.disclaimer-title {
  font-size: 13.5px;
  font-weight: 600;
}

.disclaimer-content {
  max-height: 240px;
  margin: var(--sp-3) 0;
  padding: var(--sp-4);
  border: 1px solid var(--border-light);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
  font-size: 13px;
  line-height: 1.85;
  color: var(--text-secondary);
  white-space: pre-wrap;
}

.disclaimer-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--sp-3);
  flex-wrap: wrap;
}
</style>
