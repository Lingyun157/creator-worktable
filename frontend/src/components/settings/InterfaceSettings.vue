<script setup lang="ts">
/**
 * 界面主题 / 语言 / 更新设置 + 版本检查（API.md 附录 system.* / 5.2-5.3）
 * 主题为即时生效项：切换后立即 applyTheme 并落库，不走统一保存。
 */
import { computed, onMounted, ref } from 'vue'
import { useSettingStore } from '@/stores'
import { ApiError, systemApi } from '@/api'
import type { AppSettings, SkinId, ThemeMode, VersionResult } from '@/types'
import { formatDateTime } from '@/utils/format'
import SettingsSection from './SettingsSection.vue'
import SettingField from './SettingField.vue'
import SkinPresetPicker from './SkinPresetPicker.vue'
import SkinCustomizer from './SkinCustomizer.vue'

const props = defineProps<{
  model: AppSettings
  disabled?: boolean
}>()

const emit = defineEmits<{
  (e: 'theme-change', mode: ThemeMode): void
}>()

const settingStore = useSettingStore()

const themeOptions: Array<{ value: ThemeMode; label: string }> = [
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
  { value: 'auto', label: '跟随系统' },
]

function onThemeChange(val: string | number | boolean) {
  const mode = val as ThemeMode
  props.model['system.theme'] = mode
  settingStore.applyTheme(mode)
  emit('theme-change', mode)
}

/** 皮肤由选择器内部即时切换并静默落库，这里只同步草稿避免误报「未保存」 */
function onSkinChange(id: SkinId) {
  props.model['system.skin'] = id
}

/* ---------------- 版本信息与检查更新 ---------------- */

const versionInfo = ref<VersionResult | null>(null)
const checking = ref(false)
/** 检查失败提示（70002 等）——静默降级，不影响使用 */
const checkError = ref<string | null>(null)

const update = computed(() => settingStore.updateInfo)
const currentVersion = computed(
  () => update.value?.current_version ?? versionInfo.value?.version ?? settingStore.health?.version ?? '—',
)

async function checkUpdate() {
  checking.value = true
  checkError.value = null
  try {
    await settingStore.checkUpdate(true)
  } catch (e) {
    const err = e as ApiError
    checkError.value = err.code === 70002 ? '检查失败，不影响使用' : `检查失败：${err.message}`
  } finally {
    checking.value = false
  }
}

function openReleasePage() {
  const url = update.value?.download_url
  if (url) window.open(url, '_blank', 'noopener')
}

onMounted(async () => {
  try {
    versionInfo.value = await systemApi.version()
  } catch {
    versionInfo.value = null
  }
})
</script>

<template>
  <SettingsSection
    id="interface"
    title="界面与更新"
    description="主题与皮肤预设切换即时生效，其余项随「保存设置」一并提交。"
  >
    <SettingField label="界面主题" hint="选择「跟随系统」时会随操作系统深浅色自动切换。">
      <el-radio-group
        :model-value="model['system.theme']"
        :disabled="disabled"
        @change="onThemeChange"
      >
        <el-radio-button v-for="item in themeOptions" :key="item.value" :value="item.value">
          <span class="theme-option">
            {{ item.label }}
          </span>
        </el-radio-button>
      </el-radio-group>
    </SettingField>

    <SettingField
      label="界面皮肤"
      hint="预设切换即时生效并记住选择。关闭爱弥斯主题后，角色立绘、组件贴图与配色层会一起停用，回到原生简洁界面。"
    >
      <SkinPresetPicker
        :model-value="model['system.skin']"
        :disabled="disabled"
        @change="onSkinChange"
      />
    </SettingField>

    <div class="skin-customizer-wrap">
      <SkinCustomizer />
    </div>

    <SettingField label="界面语言">
      <el-select v-model="model['system.language']" :disabled="disabled" class="ctrl-md">
        <el-option label="简体中文" value="zh-CN" />
        <el-option label="English（暂未支持）" value="en-US" disabled />
      </el-select>
    </SettingField>

    <SettingField label="启动时检查更新" hint="启动后静默查询最新版本，仅在有更新时提示。">
      <el-switch v-model="model['system.auto_check_update']" :disabled="disabled" />
    </SettingField>

    <SettingField label="更新检查地址" hint="留空使用内置地址；内网环境可自行指向镜像地址。">
      <el-input
        v-model="model['system.update_url']"
        :disabled="disabled"
        placeholder="留空使用内置地址"
        clearable
      />
    </SettingField>

    <SettingField label="任务记录保留天数" hint="超出天数的历史任务记录会在数据清理时被清除。">
      <el-input-number
        v-model="model['system.keep_task_days']"
        :min="1"
        :max="3650"
        :disabled="disabled"
      />
    </SettingField>

    <div class="version-block">
      <div class="version-block__head">
        <div>
          <div class="version-block__title">版本检查</div>
          <div class="version-block__meta">
            当前版本 <span class="mono">{{ currentVersion }}</span>
            <template v-if="versionInfo">
              · Python <span class="mono">{{ versionInfo.python }}</span>
              · <span class="mono">{{ versionInfo.platform }}</span>
              · 构建 <span class="mono">{{ versionInfo.build }}</span>
            </template>
          </div>
        </div>
        <el-button size="small" type="primary" plain :loading="checking" @click="checkUpdate">
          检查更新
        </el-button>
      </div>

      <el-alert
        v-if="update?.has_update"
        class="mt-3"
        type="success"
        :closable="false"
        :title="`发现新版本 ${update.latest_version}`"
      >
        <div class="update-body">
          <p class="text-sm text-secondary">{{ update.release_notes || '暂无更新说明' }}</p>
          <p class="text-xs text-muted">
            发布时间：{{ formatDateTime(update.published_at) }}
          </p>
          <el-button
            v-if="update.download_url"
            type="primary"
            size="small"
            class="mt-3"
            @click="openReleasePage"
          >
            打开发布页
          </el-button>
        </div>
      </el-alert>

      <div v-else-if="update" class="version-block__latest">
        <el-tag size="small" type="success" effect="plain">已是最新版本</el-tag>
        <span class="text-xs text-muted">
          最新版本 {{ update.latest_version }} · 检查于 {{ formatDateTime(update.checked_at) }}
        </span>
      </div>

      <p v-else-if="!checking" class="text-xs text-muted version-block__idle">
        点击「检查更新」查询最新版本（结果缓存 6 小时）。
      </p>

      <p v-if="checkError" class="version-block__error">
        <span>{{ checkError }}</span>
      </p>
    </div>
  </SettingsSection>
</template>

<style scoped>
.theme-option {
  display: inline-flex;
  align-items: center;
  gap: 5px;
}

.skin-customizer-wrap {
  margin-top: var(--sp-4);
  padding-top: var(--sp-4);
  border-top: 1px dashed var(--border-light);
}

.version-block {
  margin-top: var(--sp-4);
  padding: var(--sp-4);
  border: 1px dashed var(--border-strong);
  border-radius: var(--r-md);
  background: var(--bg-surface-2);
}

.version-block__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--sp-4);
  flex-wrap: wrap;
}

.version-block__title {
  font-size: 13.5px;
  font-weight: 600;
}

.version-block__meta {
  margin-top: 2px;
  font-size: 12px;
  color: var(--text-muted);
}

.version-block__latest {
  display: flex;
  align-items: center;
  gap: var(--sp-2);
  margin-top: var(--sp-3);
}

.version-block__idle {
  margin-top: var(--sp-3);
}

.version-block__error {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: var(--sp-3);
  font-size: 12.5px;
  color: var(--accent-amber);
}

.update-body p {
  margin-top: var(--sp-2);
}

.ctrl-md {
  width: 260px;
  max-width: 100%;
}
</style>
