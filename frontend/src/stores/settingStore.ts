/**
 * 设置 Store：设置项加载/保存、主题应用、系统健康与免责声明
 *
 * 后端不可用时使用 DEFAULT_SETTINGS 兜底，保证界面不白屏。
 */
import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { settingApi, systemApi } from '@/api'
import type {
  AppSettings,
  Disclaimer,
  HealthResult,
  SettingsPatch,
  SkinId,
  ThemeMode,
  UpdateCheckResult,
} from '@/types'
import type { ToolInfo } from '@/types/tool'
import { toolApi } from '@/api'
import { notifyError, notifySuccess } from '@/api/http'
// 直接引 core 而不是 @/skins 出口：出口会带上 useSkin，而 useSkin 依赖本 store
import { applySkin, isSkinId } from '@/skins/core'

const THEME_STORAGE_KEY = 'wt-theme'

/** 设置项默认值（API.md 附录），后端不可用时的兜底 */
export const DEFAULT_SETTINGS: AppSettings = {
  'storage.download_dir': '',
  'storage.organize_by_platform': true,
  'storage.category_subdir': true,
  'storage.temp_dir': '',
  'download.default_quality': 'original',
  'download.default_media_type': 'video',
  'download.max_concurrent': 3,
  'download.retry_times': 2,
  'download.retry_delay': 3,
  'download.timeout': 30,
  'download.naming_template': '{title}-{author}-{quality}',
  'download.auto_add_to_library': true,
  'download.remove_watermark': true,
  'download.user_agent': null,
  'download.cookie_bilibili': null,
  'download.cookie_douyin': null,
  'library.default_category_id': 0,
  'library.auto_scan_on_start': false,
  'tools.ffmpeg_path': null,
  'tools.yt_dlp_path': null,
  'tools.douyin_cli_path': 'D:/douyin-open-cli/bin/douyin-open-cli.exe',
  'tools.output_dir': '',
  'tools.hardware_accel': false,
  'tools.subtitle_model': 'base',
  'backup.default_target': '',
  'backup.format': 'zip',
  'system.theme': 'light',
  'system.skin': 'aemeath',
  'system.language': 'zh-CN',
  'system.auto_check_update': true,
  'system.update_url': '',
  'system.keep_task_days': 30,
  'agent.allow_write_tools': true,
  'agent.knowledge_dirs': null,
  'compliance.disclaimer_accepted': false,
  'compliance.disclaimer_version': null,
  // AI 智能成片
  'agent.llm_provider': 'anthropic',
  'agent.llm_base_url': null,
  'agent.llm_api_key': null,
  'agent.llm_model': 'claude-opus-4-1',
  'agent.llm_max_tokens': 4096,
  'agent.llm_temperature': 0.7,
  'agent.image_provider': 'openai',
  'agent.image_base_url': null,
  'agent.image_api_key': null,
  'agent.image_model': 'gpt-image-1',
  'agent.image_size': '1536x1024',
  'agent.image_reuse_llm_key': true,
  'agent.node_path': null,
  'agent.npm_path': null,
  'agent.remotion_dir': null,
}

export const useSettingStore = defineStore('setting', () => {
  const settings = ref<AppSettings>({ ...DEFAULT_SETTINGS })
  const loading = ref(false)
  const saving = ref(false)
  /** 后端是否不可用（用于顶部提示条） */
  const backendDown = ref(false)
  const lastError = ref<string | null>(null)
  const loaded = ref(false)

  /** 主题模式 */
  const themeMode = ref<ThemeMode>(readStoredTheme())
  /** 系统健康 */
  const health = ref<HealthResult | null>(null)
  /** 免责声明 */
  const disclaimer = ref<Disclaimer | null>(null)
  /** 免责声明弹窗是否可见 */
  const disclaimerVisible = ref(false)
  /** 工具清单（缓存，供创作工具页与设置页共用） */
  const tools = ref<ToolInfo[]>([])
  const ffmpegAvailable = ref(false)
  /** 版本检查结果 */
  const updateInfo = ref<UpdateCheckResult | null>(null)

  /* ---------------- 主题 ---------------- */

  function readStoredTheme(): ThemeMode {
    const stored = localStorage.getItem(THEME_STORAGE_KEY)
    return stored === 'dark' || stored === 'light' || stored === 'auto' ? stored : 'auto'
  }

  const isDark = computed(() => {
    if (themeMode.value === 'dark') return true
    if (themeMode.value === 'light') return false
    return window.matchMedia('(prefers-color-scheme: dark)').matches
  })

  /** 把主题模式作用到 html.dark 上 */
  function applyTheme(mode?: ThemeMode) {
    const next = mode ?? themeMode.value
    themeMode.value = next
    localStorage.setItem(THEME_STORAGE_KEY, next)
    const dark =
      next === 'dark' ||
      (next === 'auto' && window.matchMedia('(prefers-color-scheme: dark)').matches)
    document.documentElement.classList.toggle('dark', dark)
  }

  /** 监听系统主题变化（auto 模式下实时跟随） */
  function watchSystemTheme() {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const handler = () => {
      if (themeMode.value === 'auto') applyTheme('auto')
    }
    if (typeof mq.addEventListener === 'function') mq.addEventListener('change', handler)
    else if (typeof mq.addListener === 'function') mq.addListener(handler)
  }

  /* ---------------- 皮肤预设 ---------------- */

  /**
   * 以后端值为准同步皮肤，但只在后端「被显式保存过」时才覆盖本机选择。
   * 否则离线期间用户在本机切到原生简洁，后端一恢复就被默认值顶回爱弥斯。
   */
  function syncSkinFromBackend(data: AppSettings): void {
    const value = data['system.skin']
    const customized = data._meta?.customized ?? []
    if (isSkinId(value) && customized.includes('system.skin')) applySkin(value)
  }

  /**
   * 切换皮肤：视觉由 core.applySkin 立即完成，这里只负责落库。
   * 后端不可用时静默降级，本机 localStorage 仍保有选择，下次启动照旧生效。
   */
  async function saveSkin(id: SkinId): Promise<void> {
    settings.value = { ...settings.value, 'system.skin': id }
    try {
      const data = await settingApi.updateQuiet({ 'system.skin': id })
      settings.value = { ...DEFAULT_SETTINGS, ...data }
    } catch {
      /* 离线：保留上面的本机值，不弹错误提示 */
    }
  }

  /* ---------------- 设置加载 / 保存 ---------------- */

  async function loadSettings(force = false) {
    if (loaded.value && !force) return settings.value
    loading.value = true
    try {
      const data = await settingApi.all()
      settings.value = { ...DEFAULT_SETTINGS, ...data }
      backendDown.value = false
      lastError.value = null
      loaded.value = true
      // 以后端设置为准同步主题与皮肤
      const theme = settings.value['system.theme']
      if (theme === 'light' || theme === 'dark' || theme === 'auto') applyTheme(theme)
      syncSkinFromBackend(settings.value)
      // 免责声明未接受则弹窗
      if (settings.value['compliance.disclaimer_accepted'] !== true) {
        void loadDisclaimer()
      }
    } catch (e) {
      backendDown.value = true
      lastError.value = (e as Error).message
      notifyError('设置加载失败，已使用默认值（后端服务可能未启动）')
    } finally {
      loading.value = false
    }
    return settings.value
  }

  async function saveSettings(patch: SettingsPatch, silent = false) {
    saving.value = true
    try {
      const data = await settingApi.update(patch)
      settings.value = { ...DEFAULT_SETTINGS, ...data }
      const theme = settings.value['system.theme']
      if (theme === 'light' || theme === 'dark' || theme === 'auto') applyTheme(theme)
      syncSkinFromBackend(settings.value)
      if (!silent) notifySuccess('设置已保存')
      return settings.value
    } catch (e) {
      lastError.value = (e as Error).message
      throw e
    } finally {
      saving.value = false
    }
  }

  async function resetSettings(keys: string[] = []) {
    saving.value = true
    try {
      const data = await settingApi.reset(keys)
      settings.value = { ...DEFAULT_SETTINGS, ...data }
      applyTheme(settings.value['system.theme'])
      syncSkinFromBackend(settings.value)
      notifySuccess(keys.length ? '已恢复所选设置项默认值' : '已恢复全部默认设置')
      return settings.value
    } finally {
      saving.value = false
    }
  }

  /* ---------------- 系统信息 ---------------- */

  async function loadHealth(): Promise<HealthResult | null> {
    try {
      const data = await systemApi.health()
      health.value = data
      backendDown.value = false
      return data
    } catch {
      backendDown.value = true
      health.value = null
      return null
    }
  }

  async function loadDisclaimer(): Promise<Disclaimer | null> {
    try {
      const data = await systemApi.disclaimer()
      disclaimer.value = data
      if (!data.accepted) disclaimerVisible.value = true
      return data
    } catch {
      return null
    }
  }

  async function acceptDisclaimer(version: string) {
    const res = await systemApi.acceptDisclaimer({ version, accepted: true })
    if (disclaimer.value) {
      disclaimer.value = { ...disclaimer.value, accepted: true, accepted_at: res.accepted_at }
    }
    disclaimerVisible.value = false
    settings.value['compliance.disclaimer_accepted'] = true
    settings.value['compliance.disclaimer_version'] = version
    notifySuccess('已确认使用声明')
    return res
  }

  async function checkUpdate(force = false): Promise<UpdateCheckResult | null> {
    try {
      const data = await systemApi.checkUpdate(force)
      updateInfo.value = data
      return data
    } catch (e) {
      throw e
    }
  }

  async function loadTools(force = false): Promise<ToolInfo[]> {
    if (tools.value.length > 0 && !force) return tools.value
    try {
      const data = await toolApi.list(true)
      tools.value = data.tools ?? []
      ffmpegAvailable.value = Boolean(data.ffmpeg_available)
      return tools.value
    } catch {
      tools.value = []
      return []
    }
  }

  /** 依赖可用性快捷查询 */
  function dependencyAvailable(key: string): boolean {
    return Boolean(health.value?.dependencies?.find((d) => d.key === key)?.available)
  }

  const mockMode = computed(() => Boolean(health.value?.mock_mode))

  return {
    settings,
    loading,
    saving,
    loaded,
    backendDown,
    lastError,
    themeMode,
    isDark,
    health,
    disclaimer,
    disclaimerVisible,
    tools,
    ffmpegAvailable,
    updateInfo,
    mockMode,
    applyTheme,
    watchSystemTheme,
    saveSkin,
    loadSettings,
    saveSettings,
    resetSettings,
    loadHealth,
    loadDisclaimer,
    acceptDisclaimer,
    checkUpdate,
    loadTools,
    dependencyAvailable,
  }
})
