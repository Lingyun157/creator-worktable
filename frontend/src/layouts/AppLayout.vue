<script setup lang="ts">
/**
 * 整体布局：左侧导航栏（可折叠）+ 顶部栏（全局任务进度指示、主题切换）+ 右侧主内容区
 * 纯 SPA，无 SSR（PRD 4.1）
 */
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import GlobalTaskIndicator from '@/components/GlobalTaskIndicator.vue'
import { useSettingStore } from '@/stores'
import { formatVersion } from '@/layouts/version'

const route = useRoute()
const router = useRouter()
const settingStore = useSettingStore()

const collapsed = ref(localStorage.getItem('wt-sidebar-collapsed') === '1')

/** 固定六项导航（PRD 4.1） */
const navItems = computed(() =>
  router
    .getRoutes()
    .filter((r) => r.meta?.nav)
    .sort((a, b) => (a.meta?.order ?? 99) - (b.meta?.order ?? 99))
    .map((r) => ({
      path: r.path,
      title: (r.meta?.title as string) ?? '',
      icon: (r.meta?.icon as string) ?? 'Menu',
    })),
)

const activePath = computed(() => {
  const matched = navItems.value.find((n) =>
    n.path === '/' ? route.path === '/' : route.path.startsWith(n.path),
  )
  return matched?.path ?? route.path
})

const pageTitle = computed(() => (route.meta?.title as string) ?? '创作者多功能工作台')

const appVersion = computed(() => settingStore.health?.version ?? '1.0.0')

const themeLabel = computed(() => {
  const map = { light: '浅色', dark: '深色', auto: '跟随系统' } as const
  return map[settingStore.themeMode] ?? '跟随系统'
})

function toggleCollapse() {
  collapsed.value = !collapsed.value
  localStorage.setItem('wt-sidebar-collapsed', collapsed.value ? '1' : '0')
}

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

onMounted(() => {
  document.documentElement.style.setProperty('--sidebar-collapsed', collapsed.value ? '1' : '0')
})
</script>

<template>
  <div class="layout" :class="{ 'layout--collapsed': collapsed }">
    <!-- ============ 侧边栏 ============ -->
    <aside class="sidebar">
      <div class="sidebar__brand" @click="go('/')">
        <div class="brand__logo">
          <svg viewBox="0 0 32 32" width="20" height="20" aria-hidden="true">
            <defs>
              <linearGradient id="wtLogo" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#fff" stop-opacity="1" />
                <stop offset="100%" stop-color="#fff" stop-opacity="0.75" />
              </linearGradient>
            </defs>
            <path
              d="M6 22V10l5 7 5-7v12"
              fill="none"
              stroke="url(#wtLogo)"
              stroke-width="2.4"
              stroke-linecap="round"
              stroke-linejoin="round"
            />
            <circle cx="24" cy="11" r="2.6" fill="#fff" />
            <path
              d="M21 22h6"
              stroke="#fff"
              stroke-width="2.4"
              stroke-linecap="round"
              opacity="0.8"
            />
          </svg>
        </div>
        <transition name="fade-slide">
          <div v-if="!collapsed" class="brand__text">
            <div class="brand__name">创作工作台</div>
            <div class="brand__version mono">v{{ formatVersion(appVersion) }}</div>
          </div>
        </transition>
      </div>

      <nav class="sidebar__nav wt-scroll">
        <button
          v-for="item in navItems"
          :key="item.path"
          class="nav-item"
          :class="{ 'nav-item--active': activePath === item.path }"
          :title="collapsed ? item.title : undefined"
          @click="go(item.path)"
        >
          <span class="nav-item__bar" />
          <el-icon class="nav-item__icon"><component :is="item.icon" /></el-icon>
          <span v-if="!collapsed" class="nav-item__label">{{ item.title }}</span>
        </button>
      </nav>

      <div class="sidebar__footer">
        <div class="backend-status" :class="{ 'is-down': settingStore.backendDown }">
          <span class="dot" />
          <span v-if="!collapsed" class="text-xs">
            {{ settingStore.backendDown ? '后端未连接' : '本地服务正常' }}
          </span>
        </div>
      </div>
    </aside>

    <!-- ============ 主区 ============ -->
    <div class="main">
      <header class="topbar wt-glass">
        <div class="topbar__left">
          <button class="icon-btn" :title="collapsed ? '展开导航' : '收起导航'" @click="toggleCollapse">
            <el-icon><Fold v-if="!collapsed" /><Expand v-else /></el-icon>
          </button>
          <div class="topbar__title">
            <span class="topbar__eyebrow">{{ route.name === 'dashboard' ? 'OVERVIEW' : 'WORKSPACE' }}</span>
            <h1 class="topbar__heading">{{ pageTitle }}</h1>
          </div>
        </div>

        <div class="topbar__right">
          <div v-if="settingStore.mockMode" class="chip chip--amber" title="未安装 yt-dlp 或平台接口不可达">
            <el-icon><WarningFilled /></el-icon>
            <span>模拟模式</span>
          </div>

          <GlobalTaskIndicator />

          <button class="icon-btn" :title="`主题：${themeLabel}`" @click="cycleTheme">
            <el-icon>
              <Moon v-if="settingStore.isDark" />
              <Sunny v-else />
            </el-icon>
          </button>

          <button class="icon-btn" title="设置" @click="go('/settings')">
            <el-icon><Setting /></el-icon>
          </button>
        </div>
      </header>

      <main class="content wt-scroll">
        <div class="content__inner">
          <el-alert
            v-if="settingStore.backendDown"
            class="mb-4"
            type="warning"
            show-icon
            :closable="false"
            title="无法连接后端服务"
            description="后端 http://127.0.0.1:8000 未响应，页面展示为空数据。请启动后端服务后点击右上角重试。"
          >
            <template #default>
              <div class="flex-between gap-3">
                <span class="text-sm text-secondary">
                  后端 http://127.0.0.1:8000 未响应，页面已进入只读降级状态。
                </span>
                <el-button size="small" @click="settingStore.loadSettings(true)">重试连接</el-button>
              </div>
            </template>
          </el-alert>

          <slot />
        </div>
      </main>
    </div>
  </div>
</template>

<style scoped src="./AppLayout.css"></style>
