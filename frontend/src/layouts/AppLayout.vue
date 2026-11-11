<script setup lang="ts">
/**
 * 整体布局：左侧固定导航栏 + 顶部工具条 + 内容舞台 + 右侧详情面板
 *
 * 复刻「创作者工作台」三栏工作台视觉：
 * - 左侧固定栏承载品牌字标与全局导航（图标 + 文案，激活态左侧品牌渐变指示条）；
 * - 顶部工具条承载面包屑（品牌 / 当前页）与全局操作（任务、主题）；
 * - 内容区是独立滚动舞台，每页自带 editorial 大标题开场；
 * - 右侧详情面板全局挂载，由 useDetailPanel 驱动，素材库等页面点击卡片唤起。
 *
 * 动效体系（Apple 级）：氛围光斑漂浮 + 指针视差、顶部滚动渐变进度条、
 * 导航激活指示条弹簧展开、顶栏滚动后加深投影、状态点呼吸涟漪。
 */
import { computed, type Component, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  HomeFilled,
  Download,
  Files,
  MagicStick,
  Film,
  List,
  Setting,
  ArrowRight,
  Brush,
  Select,
} from '@element-plus/icons-vue'
import GlobalTaskIndicator from '@/components/GlobalTaskIndicator.vue'
import MusicPlayer from '@/components/MusicPlayer.vue'
import SideDetailPanel from '@/components/SideDetailPanel.vue'
import { useSettingStore } from '@/stores'
import { useSkin } from '@/skins'
import { navIconSrc } from '@/skins/navIcons'
import type { SkinId } from '@/types'
import { useDockScroll, usePointerParallax } from '@/composables/useMotion'
import { formatVersion } from '@/layouts/version'

const route = useRoute()
const router = useRouter()
const settingStore = useSettingStore()
const { skin, presets, setSkin, presetName } = useSkin()

/** 原生简洁预设保留 Element Plus 线性图标，另外两档用插画图标 */
const useIllustratedIcons = computed(() => skin.value !== 'native')

/** 皮肤快捷菜单：三档预设都能从顶栏直接切，不必进设置页 */
const currentSkinName = computed(() => presetName(skin.value))
function chooseSkin(id: SkinId): void {
  if (id === skin.value) return
  setSkin(id)
  ElMessage({ message: `界面皮肤：${presetName(id)}`, type: 'success', duration: 1500 })
}

/** 路由 meta.icon -> 组件 映射。
 *  七项导航都要在这里注册：router/index.ts 里 AI 成片写的是 'Film'，
 *  漏注册时 <component :is="undefined"> 会静默渲染成空，侧栏就少一个图标。 */
const iconMap: Record<string, Component> = {
  HomeFilled,
  Download,
  Files,
  MagicStick,
  Film,
  List,
  Setting,
}

/** 固定六项导航（PRD 4.1） */
const navItems = computed(() =>
  router
    .getRoutes()
    .filter((r) => r.meta?.nav)
    .sort((a, b) => (a.meta?.order ?? 99) - (b.meta?.order ?? 99))
    .map((r) => ({
      path: r.path,
      title: (r.meta?.title as string) ?? '',
      icon: (r.meta?.icon as string) ?? '',
    })),
)

const activePath = computed(() => {
  const matched = navItems.value.find((n) =>
    n.path === '/' ? route.path === '/' : route.path.startsWith(n.path),
  )
  return matched?.path ?? route.path
})

const pageTitle = computed(() => (route.meta?.title as string) ?? '工作台')
const appVersion = computed(() => settingStore.health?.version ?? '1.0.0')

const themeLabel = computed(() => {
  const map = { light: '浅色', dark: '深色', auto: '跟随系统' } as const
  return map[settingStore.themeMode] ?? '跟随系统'
})

/** 下一档主题的预览文案（按钮上显示点击后的结果） */
const nextThemeLabel = computed(() => {
  const order = ['light', 'dark', 'auto'] as const
  const idx = order.indexOf(settingStore.themeMode)
  const next = order[(idx + 1) % order.length]
  const map = { light: '浅色', dark: '深色', auto: '跟随系统' } as const
  return map[next]
})

/** 主题在 light → dark → auto 之间循环 */
async function cycleTheme() {
  const order = ['light', 'dark', 'auto'] as const
  const idx = order.indexOf(settingStore.themeMode)
  const next = order[(idx + 1) % order.length]
  settingStore.applyTheme(next)
  ElMessage({ message: `主题：${themeLabel.value}`, type: 'success', duration: 1500 })
  try {
    await settingStore.saveSettings({ 'system.theme': next }, true)
  } catch {
    // 后端不可用时仅本地生效，静默降级
  }
}

function go(path: string) {
  void router.push(path)
}

/* ================= 滚动状态：进度 + 顶栏收缩 ================= */
const stageRef = ref<HTMLElement>()
const { progress, condensed } = useDockScroll(stageRef)

/* ================= 氛围光斑：漂浮 + 指针视差 ================= */
usePointerParallax()
</script>

<template>
  <div class="shell">
    <!-- ============ 氛围光斑层（漂浮 + 指针视差） ============ -->
    <div class="ambience" aria-hidden="true">
      <div class="orb orb--blue" style="--depth: 26" />
      <div class="orb orb--violet" style="--depth: -18" />
      <div class="orb orb--cyan" style="--depth: 14" />
    </div>

    <!-- ============ 滚动进度条 ============ -->
    <div
      class="scroll-progress"
      :class="{ 'is-on': progress > 0.002 }"
      :style="{ '--p': progress }"
      aria-hidden="true"
    />

    <!-- ============ 左侧固定导航栏 ============ -->
    <aside class="sidebar">
      <div
        class="sidebar__brand"
        :title="`创作工作台 v${formatVersion(appVersion)}`"
        @click="go('/')"
      >
        <span class="sidebar__beacon" aria-hidden="true" />
        <span class="sidebar__name"><span class="accent">创</span>作工作台</span>
      </div>

      <nav class="sidebar__nav wt-scroll">
        <button
          v-for="item in navItems"
          :key="item.path"
          class="nav-item"
          :class="{ 'is-active': activePath === item.path }"
          type="button"
          :aria-current="activePath === item.path ? 'page' : undefined"
          @click="go(item.path)"
        >
          <span class="nav-item__bar" aria-hidden="true" />
          <span class="nav-item__icon" aria-hidden="true">
            <img
              v-if="useIllustratedIcons"
              class="nav-item__icon-img"
              :src="navIconSrc(item.path)"
              alt=""
            />
            <el-icon v-else :size="18"><component :is="iconMap[item.icon]" /></el-icon>
          </span>
          <span class="nav-item__label">{{ item.title }}</span>
        </button>
      </nav>

      <div class="sidebar__foot">
        <span
          v-if="settingStore.mockMode"
          class="sidebar-chip sidebar-chip--amber"
          title="未安装 yt-dlp 或平台接口不可达"
        >
          模拟模式
        </span>

        <div class="sidebar__status">
          <span
            class="sidebar-status"
            :class="{ 'is-down': settingStore.backendDown }"
            :title="settingStore.backendDown ? '后端未连接' : '本地服务正常'"
          />
          <span class="sidebar-status__text">
            {{ settingStore.backendDown ? '离线' : '在线' }}
          </span>
        </div>

        <button
          class="sidebar-btn wt-press"
          type="button"
          :title="`主题：${themeLabel}（点击切换）`"
          @click="cycleTheme"
        >
          <span class="sidebar-btn__dot" :class="`is-${settingStore.themeMode}`" />
          {{ nextThemeLabel }}主题
        </button>
      </div>
    </aside>

    <!-- ============ 主区域（顶栏 + 舞台） ============ -->
    <div class="main">
      <header class="topbar" :class="{ 'is-condensed': condensed }">
        <div class="topbar__lead">
          <span class="topbar__crumb">创作者多功能工作台</span>
          <el-icon class="topbar__sep" :size="13"><ArrowRight /></el-icon>
          <span class="topbar__title">{{ pageTitle }}</span>
        </div>

        <div class="topbar__actions">
          <GlobalTaskIndicator />
          <el-popover
            placement="bottom-end"
            :width="224"
            trigger="click"
            popper-class="skin-popover"
          >
            <template #reference>
              <button
                class="skin-switch wt-press"
                type="button"
                :title="`界面皮肤：${currentSkinName}（点击切换）`"
                aria-label="切换界面皮肤"
              >
                <el-icon :size="16"><Brush /></el-icon>
              </button>
            </template>
            <div class="skin-popover__head">界面皮肤</div>
            <button
              v-for="preset in presets"
              :key="preset.id"
              class="skin-popover__item"
              :class="{ 'is-active': skin === preset.id }"
              type="button"
              @click="chooseSkin(preset.id)"
            >
              <span>{{ preset.name }}</span>
              <el-icon v-if="skin === preset.id" :size="14"><Select /></el-icon>
            </button>
            <div class="skin-popover__foot">自定义素材请到「设置 → 界面与更新」上传</div>
          </el-popover>
          <MusicPlayer />
        </div>
      </header>

      <main class="stage wt-scroll" ref="stageRef">
        <div class="stage__inner">
          <el-alert
            v-if="settingStore.backendDown"
            class="stage__alert"
            type="warning"
            :closable="false"
            title="无法连接后端服务"
            description="后端服务未响应，页面展示为空数据。请启动后端服务后点击右上角重试。"
          >
            <template #default>
              <div class="flex-between gap-3">
                <span class="text-sm text-secondary">
                  后端服务未响应，页面已进入只读降级状态。
                </span>
                <el-button size="small" @click="settingStore.loadSettings(true)">重试连接</el-button>
              </div>
            </template>
          </el-alert>

          <slot />
        </div>
      </main>

      <!-- 全局右侧详情面板 -->
      <SideDetailPanel />
    </div>
  </div>
</template>

<style scoped src="./AppLayout.css"></style>

<!-- el-popover 会 teleport 到 body，scoped 样式够不到，这里补一段全局规则 -->
<style>
.skin-popover.el-popover {
  padding: 10px;
}

.skin-popover__head {
  padding: 2px 8px 8px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.16em;
  color: var(--text-muted);
}

.skin-popover__item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  padding: 8px 10px;
  border: none;
  border-radius: var(--r-sm);
  background: transparent;
  color: var(--text-secondary);
  font-family: inherit;
  font-size: 13px;
  text-align: left;
  cursor: pointer;
}

.skin-popover__item:hover {
  background: var(--bg-hover);
}

.skin-popover__item.is-active {
  background: var(--brand-primary-soft);
  color: var(--brand-primary);
  font-weight: 600;
}

.skin-popover__foot {
  margin-top: 6px;
  padding: 8px 8px 2px;
  border-top: 1px dashed var(--border-light);
  font-size: 11px;
  line-height: 1.5;
  color: var(--text-muted);
}
</style>
