<script setup lang="ts">
/**
 * 整体布局：左侧玻璃导航栏（可折叠）+ 顶部玻璃栏（全局任务进度、主题切换）+ 主内容区
 * Apple 风格：无图标装饰，文字导航 + 玻璃材质 + 大圆角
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

/** 下一档主题的预览文案（按钮上显示点击后的结果） */
const nextThemeLabel = computed(() => {
  const order = ['light', 'dark', 'auto'] as const
  const idx = order.indexOf(settingStore.themeMode)
  const next = order[(idx + 1) % order.length]
  const map = { light: '浅色', dark: '深色', auto: '跟随系统' } as const
  return map[next]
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
    <!-- ============ 侧边栏（悬浮玻璃） ============ -->
    <aside class="sidebar">
      <div class="sidebar__brand" @click="go('/')">
        <div class="brand__mark" aria-hidden="true" />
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
          <span v-if="!collapsed" class="nav-item__label">{{ item.title }}</span>
          <span v-else class="nav-item__initial">{{ item.title.slice(0, 1) }}</span>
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
      <header class="topbar">
        <div class="topbar__left">
          <button class="text-btn" :title="collapsed ? '展开导航' : '收起导航'" @click="toggleCollapse">
            {{ collapsed ? '展开' : '收起' }}
          </button>
          <div class="topbar__title">
            <span class="topbar__eyebrow">{{ route.name === 'dashboard' ? 'OVERVIEW' : 'WORKSPACE' }}</span>
            <h1 class="topbar__heading">{{ pageTitle }}</h1>
          </div>
        </div>

        <div class="topbar__right">
          <span v-if="settingStore.mockMode" class="chip chip--amber" title="未安装 yt-dlp 或平台接口不可达">
            模拟模式
          </span>

          <GlobalTaskIndicator />

          <button class="text-btn" :title="`主题：${themeLabel}（点击切换）`" @click="cycleTheme">
            {{ nextThemeLabel }}
          </button>

          <button class="text-btn" title="设置" @click="go('/settings')">设置</button>
        </div>
      </header>

      <main class="content wt-scroll">
        <div class="content__inner">
          <el-alert
            v-if="settingStore.backendDown"
            class="mb-4"
            type="warning"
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
