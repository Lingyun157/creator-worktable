<script setup lang="ts">
/**
 * 设置页（API.md 第十五章 + 附录）
 * 分组表单 + 统一保存（仅提交发生变化的键）+ 存储统计 + 数据清理 + 免责声明
 */
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { DEFAULT_SETTINGS, useSettingStore } from '@/stores'
import type { AppSettings, SettingsPatch, ThemeMode } from '@/types'
import { notifySuccess, notifyWarning } from '@/api/http'
import PageHeader from '@/components/PageHeader.vue'
import StorageSettings from '@/components/settings/StorageSettings.vue'
import DownloadDefaultsSettings from '@/components/settings/DownloadDefaultsSettings.vue'
import ToolsSettings from '@/components/settings/ToolsSettings.vue'
import BackupSettings from '@/components/settings/BackupSettings.vue'
import InterfaceSettings from '@/components/settings/InterfaceSettings.vue'
import CleanupSettings from '@/components/settings/CleanupSettings.vue'
import StorageStatsCard from '@/components/settings/StorageStatsCard.vue'
import DisclaimerCard from '@/components/settings/DisclaimerCard.vue'

const settingStore = useSettingStore()

/** 分组导航（点击滚动到对应锚点） */
const SECTIONS = [
  { id: 'storage', label: '存储路径', icon: 'FolderOpened' },
  { id: 'download', label: '下载默认值', icon: 'Download' },
  { id: 'tools', label: '工具与依赖', icon: 'Tools' },
  { id: 'backup', label: '备份', icon: 'Box' },
  { id: 'interface', label: '界面与更新', icon: 'Brush' },
  { id: 'cleanup', label: '数据清理', icon: 'Delete' },
  { id: 'stats', label: '存储统计', icon: 'PieChart' },
  { id: 'disclaimer', label: '免责声明', icon: 'Document' },
]

const activeSection = ref('storage')

/* ---------------- 草稿与变更检测 ---------------- */

const draft = ref<AppSettings>({ ...DEFAULT_SETTINGS })

function syncDraft() {
  draft.value = { ...DEFAULT_SETTINGS, ...settingStore.settings }
}

/** 键在 DEFAULT_SETTINGS 中即视为可保存项（排除后端附带的 _meta） */
const EDITABLE_KEYS = Object.keys(DEFAULT_SETTINGS)

function isSame(a: unknown, b: unknown): boolean {
  if (a === b) return true
  if (a === null || a === undefined || b === null || b === undefined) return false
  if (typeof a === 'object' || typeof b === 'object') {
    return JSON.stringify(a) === JSON.stringify(b)
  }
  return false
}

/** 与已保存设置对比，仅保留变化的键 */
const dirtyKeys = computed(() =>
  EDITABLE_KEYS.filter((key) => !isSame(draft.value[key], settingStore.settings[key])),
)

async function save() {
  if (!dirtyKeys.value.length) {
    ElMessage({ message: '没有需要保存的更改', type: 'info', duration: 1800 })
    return
  }
  const patch: SettingsPatch = {}
  for (const key of dirtyKeys.value) {
    patch[key] = draft.value[key] as string | number | boolean | null
  }
  try {
    await settingStore.saveSettings(patch)
    syncDraft()
  } catch {
    // 统一拦截器已提示，保留草稿便于修正后重试
  }
}

async function resetAll() {
  try {
    await ElMessageBox.confirm(
      '将把全部设置项恢复为默认值（素材、任务与备份文件不受影响），确定继续吗？',
      '恢复默认设置',
      { type: 'warning', confirmButtonText: '恢复默认', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await settingStore.resetSettings([])
    syncDraft()
  } catch {
    // 拦截器已提示
  }
}

async function reload() {
  await settingStore.loadSettings(true)
  syncDraft()
  void settingStore.loadHealth()
  void settingStore.loadDisclaimer()
  notifySuccess('已重新加载后端设置')
}

/* ---------------- 即时生效项：主题 ---------------- */

const THEME_LABELS: Record<ThemeMode, string> = { light: '浅色', dark: '深色', auto: '跟随系统' }

async function onThemeChange(mode: ThemeMode) {
  draft.value['system.theme'] = mode
  try {
    await settingStore.saveSettings({ 'system.theme': mode }, true)
    notifySuccess(`主题已切换为「${THEME_LABELS[mode]}」`)
  } catch {
    notifyWarning('主题已在本机生效，但保存到后端失败')
  }
}

/* ---------------- 锚点导航与滚动高亮 ---------------- */

function scrollTo(id: string) {
  activeSection.value = id
  document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

let observer: IntersectionObserver | null = null

function setupObserver() {
  if (typeof IntersectionObserver === 'undefined') return
  const nodes = SECTIONS.map((s) => document.getElementById(s.id)).filter(
    (n): n is HTMLElement => n !== null,
  )
  if (!nodes.length) return
  const root = nodes[0].closest('.wt-scroll')
  observer = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((e) => e.isIntersecting)
        .sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
      if (visible[0]?.target.id) activeSection.value = visible[0].target.id
    },
    { root, rootMargin: '-88px 0px -55% 0px', threshold: 0 },
  )
  nodes.forEach((n) => observer?.observe(n))
}

/* ---------------- 未保存提醒 ---------------- */

function onBeforeUnload(e: BeforeUnloadEvent) {
  if (!dirtyKeys.value.length) return
  e.preventDefault()
  e.returnValue = ''
}

onBeforeRouteLeave(async () => {
  if (!dirtyKeys.value.length) return true
  try {
    await ElMessageBox.confirm(
      `有 ${dirtyKeys.value.length} 项设置尚未保存，离开后修改将丢失。`,
      '有未保存的更改',
      { type: 'warning', confirmButtonText: '放弃更改', cancelButtonText: '留在此页' },
    )
    return true
  } catch {
    return false
  }
})

onMounted(async () => {
  await settingStore.loadSettings()
  syncDraft()
  void settingStore.loadHealth()
  void settingStore.loadDisclaimer()
  window.addEventListener('beforeunload', onBeforeUnload)
  await nextTick()
  setupObserver()
})

onUnmounted(() => {
  observer?.disconnect()
  window.removeEventListener('beforeunload', onBeforeUnload)
})
</script>

<template>
  <div class="settings-page">
    <PageHeader
      title="设置"
      icon="Setting"
      description="所有设置项取后端当前生效值，修改后统一提交；仅发生变化的键会被写入。"
    >
      <template #actions>
        <span v-if="dirtyKeys.length" class="dirty-chip">
          <el-icon><WarningFilled /></el-icon>
          <span>有未保存的更改（{{ dirtyKeys.length }} 项）</span>
        </span>
        <el-button :loading="settingStore.loading" @click="reload">重新加载</el-button>
        <el-button @click="resetAll">恢复默认</el-button>
        <el-button
          type="primary"
          :loading="settingStore.saving"
          :disabled="!dirtyKeys.length"
          @click="save"
        >
          保存设置
        </el-button>
      </template>
    </PageHeader>

    <nav class="settings-nav">
      <button
        v-for="item in SECTIONS"
        :key="item.id"
        type="button"
        class="settings-nav__item"
        :class="{ 'is-active': activeSection === item.id }"
        @click="scrollTo(item.id)"
      >
        <el-icon><component :is="item.icon" /></el-icon>
        <span>{{ item.label }}</span>
      </button>
    </nav>

    <div class="settings-body">
      <StorageSettings id="storage" :model="draft" :disabled="settingStore.saving" />
      <DownloadDefaultsSettings id="download" :model="draft" :disabled="settingStore.saving" />
      <ToolsSettings id="tools" :model="draft" :disabled="settingStore.saving" />
      <BackupSettings id="backup" :model="draft" :disabled="settingStore.saving" />
      <InterfaceSettings
        id="interface"
        :model="draft"
        :disabled="settingStore.saving"
        @theme-change="onThemeChange"
      />
      <CleanupSettings id="cleanup" />
      <StorageStatsCard id="stats" />
      <DisclaimerCard id="disclaimer" />
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  padding-bottom: var(--sp-8);
}

.dirty-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 30px;
  padding: 0 12px;
  border-radius: var(--r-full);
  background: var(--accent-amber-soft);
  color: var(--accent-amber);
  font-size: 12.5px;
  font-weight: 500;
}

.settings-nav {
  position: sticky;
  top: 0;
  z-index: var(--z-sticky);
  display: flex;
  gap: var(--sp-1);
  flex-wrap: wrap;
  margin-bottom: var(--sp-4);
  padding: var(--sp-2);
  border: 1px solid var(--border-base);
  border-radius: var(--r-lg);
  background: var(--bg-glass);
  backdrop-filter: blur(14px);
  -webkit-backdrop-filter: blur(14px);
  box-shadow: var(--shadow-xs);
}

.settings-nav__item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 32px;
  padding: 0 12px;
  border: 1px solid transparent;
  border-radius: var(--r-full);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 13px;
  cursor: pointer;
  transition: all var(--dur-fast) var(--ease-out);
}
.settings-nav__item:hover {
  background: var(--bg-hover);
  color: var(--text-primary);
}
.settings-nav__item.is-active {
  border-color: var(--brand-primary-fade);
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  font-weight: 600;
}

.settings-body {
  display: flex;
  flex-direction: column;
  gap: var(--sp-5);
}
</style>
