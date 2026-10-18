<script setup lang="ts">
/**
 * 存储路径设置（API.md 附录 storage.*，路径校验走 15.4）
 * 说明：本组件直接修改父级传入的草稿对象，保存由页面统一提交。
 */
import { ref } from 'vue'
import { settingApi } from '@/api'
import type { AppSettings, StorageValidateResult } from '@/types'
import { formatBytes } from '@/utils/format'
import { notifyWarning } from '@/api/http'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'
import PathInput from '@/components/PathInput.vue'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

const validating = ref(false)
const result = ref<StorageValidateResult | null>(null)

async function validateDownloadDir() {
  const path = String(props.model['storage.download_dir'] ?? '').trim()
  if (!path) {
    notifyWarning('请先填写素材下载目录')
    return
  }
  validating.value = true
  result.value = null
  try {
    result.value = await settingApi.validateStorage({ path, create: true })
  } catch (e) {
    result.value = {
      path,
      exists: false,
      created: false,
      writable: false,
      is_dir: false,
      free_space: null,
      error: (e as Error).message,
    }
  } finally {
    validating.value = false
  }
}

function onDirChange() {
  result.value = null
}
</script>

<template>
  <SettingsSection
    id="storage"
    title="存储路径"
    icon="FolderOpened"
    description="下载素材、分类子目录与临时分片的落盘位置，修改后建议先做一次可用性校验。"
  >
    <SettingField label="素材下载目录" tip="API.md 附录：storage.download_dir">
      <PathInput
        v-model="model['storage.download_dir']"
        mode="directory"
        :disabled="disabled"
        placeholder="例如 D:\素材库"
        @update:model-value="onDirChange"
      >
        <el-button
          :loading="validating"
          :disabled="disabled"
          @click="validateDownloadDir"
        >
          校验
        </el-button>
      </PathInput>

      <div
        v-if="result"
        class="validate-result"
        :class="{ 'is-bad': !result.writable || Boolean(result.error) }"
      >
        <div class="validate-result__head">
          <el-icon>
            <CircleCheckFilled v-if="result.writable && !result.error" />
            <CircleCloseFilled v-else />
          </el-icon>
          <span class="mono ellipsis">{{ result.path }}</span>
        </div>

        <div class="validate-result__tags">
          <el-tag size="small" :type="result.exists ? 'success' : 'info'" effect="plain">
            {{ result.exists ? '目录已存在' : '目录不存在' }}
          </el-tag>
          <el-tag v-if="result.created" size="small" type="success" effect="plain">已自动创建</el-tag>
          <el-tag size="small" :type="result.is_dir ? 'success' : 'danger'" effect="plain">
            {{ result.is_dir ? '是目录' : '不是目录' }}
          </el-tag>
          <el-tag size="small" :type="result.writable ? 'success' : 'danger'" effect="plain">
            {{ result.writable ? '可写' : '不可写' }}
          </el-tag>
          <el-tag v-if="result.free_space !== null" size="small" type="info" effect="plain">
            可用空间 {{ formatBytes(result.free_space) }}
          </el-tag>
        </div>

        <p v-if="result.error" class="validate-result__error">
          <el-icon><WarningFilled /></el-icon>
          <span>{{ result.error }}</span>
        </p>
      </div>
    </SettingField>

    <SettingField
      label="按平台分文件夹"
      hint="开启后素材会落到「B站素材 / 抖音素材」等子目录中，便于源站归类。"
    >
      <el-switch v-model="model['storage.organize_by_platform']" :disabled="disabled" />
    </SettingField>

    <SettingField label="按分类建子目录" hint="在平台目录之下再按素材库分类建立子目录。">
      <el-switch v-model="model['storage.category_subdir']" :disabled="disabled" />
    </SettingField>

    <SettingField
      label="临时分片目录"
      hint="下载中的临时文件与断点分片存放位置，清理「临时文件」时会清空该目录。"
    >
      <PathInput
        v-model="model['storage.temp_dir']"
        mode="directory"
        :disabled="disabled"
        placeholder="留空则使用数据目录下的 temp"
      />
    </SettingField>
  </SettingsSection>
</template>

<style scoped>
.validate-result {
  padding: var(--sp-3) var(--sp-4);
  border: 1px solid var(--border-base);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}
.validate-result.is-bad {
  border-color: var(--accent-rose);
}

.validate-result__head {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  font-size: 13px;
  color: var(--text-primary);
}
.validate-result__head .el-icon {
  color: var(--accent-emerald);
  font-size: 15px;
}
.validate-result.is-bad .validate-result__head .el-icon {
  color: var(--accent-rose);
}

.validate-result__tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: var(--sp-2);
}

.validate-result__error {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: var(--sp-2);
  font-size: 12.5px;
  color: var(--accent-rose);
}
</style>
