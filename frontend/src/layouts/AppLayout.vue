<script setup lang="ts">
/**
 * 整体布局：顶部悬浮玻璃「指挥坞」+ 全幅内容舞台
 *
 * 设计参考主流独立站（Linear / Vercel / Arc）的空间语言：
 * - 放弃「侧边栏 + 顶栏」的模板双轨，改为屏幕顶部居中的浮动玻璃圆角条，
 *   承载品牌、导航、任务与主题，像 macOS Dock 一样悬浮在内容之上；
 * - 内容区是全幅舞台：每页以自己的 editorial 大标题开场，滚动时从坞下穿过，
 *   玻璃模糊天然形成层次；
 * - 动效体系（Apple 级）：坞入场下落回弹、导航滑块跟随激活项、滚动收缩加深
 *   模糊、顶部渐变进度条、氛围光斑漂浮 + 指针视差、状态点呼吸涟漪。
 */
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import GlobalTaskIndicator from '@/components/GlobalTaskIndicator.vue'
import { useSettingStore } from '@/stores'
import { useDockScroll, usePointerParallax } from '@/composables/useMotion'
import { formatVersion } from '@/layouts/version'

const route = useRoute()
const router = useRouter()
const settingStore = useSettingStore()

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

/* ================= 滚动状态：进度 + 坞收缩 ================= */
const stageRef = ref<HTMLElement>()
const { progress, condensed } = useDockScroll(stageRef)

/* ================= 氛围光斑：漂浮 + 指针视差 ================= */
usePointerParallax()

/* ================= 导航滑块：跟随激活项弹簧滑动 ================= */
const navRef = ref<HTMLElement>()
const pill = reactive({ x: 0, w: 0, ready: false })

function movePill() {
  const nav = navRef.value
  if (!nav) return
  const active = nav.querySelector<HTMLElement>('.dock-link.is-active')
  if (!active) {
    pill.ready = false
    return
  }
  pill.x = active.offsetLeft
  pill.w = active.offsetWidth
  pill.ready = true
}

watch(activePath, () => nextTick(movePill))
watch(navItems, () => nextTick(movePill))

onMounted(() => {
  nextTick(movePill)
  // 字体加载 / 窗口尺寸变化后重新测量
  window.addEventListener('resize', movePill)
  document.fonts?.ready.then(() => nextTick(movePill)).catch(() => {})
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', movePill)
})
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

    <!-- ============ 悬浮指挥坞 ============ -->
    <header class="dock wt-glass" :class="{ 'is-condensed': condensed }">
      <div
        class="dock__brand"
        :title="`创作工作台 v${formatVersion(appVersion)}`"
        @click="go('/')"
      >
        <span class="dock__beacon" aria-hidden="true" />
        <span class="dock__name"><span class="accent">创</span>作工作台</span>
      </div>

      <span class="dock__sep" aria-hidden="true" />

      <nav class="dock__nav wt-scroll" ref="navRef">
        <span
          class="dock-pill"
          :class="{ 'is-on': pill.ready }"
          :style="{ '--pill-x': `${pill.x}px`, '--pill-w': `${pill.w}px` }"
          aria-hidden="true"
        />
        <button
          v-for="item in navItems"
          :key="item.path"
          class="dock-link"
          :class="{ 'is-active': activePath === item.path }"
          type="button"
          @click="go(item.path)"
        >
          {{ item.title }}
        </button>
      </nav>

      <span class="dock__sep" aria-hidden="true" />

      <div class="dock__tail">
        <span
          v-if="settingStore.mockMode"
          class="dock-chip dock-chip--amber"
          title="未安装 yt-dlp 或平台接口不可达"
        >
          模拟模式
        </span>

        <span
          class="dock-status"
          :class="{ 'is-down': settingStore.backendDown }"
          :title="settingStore.backendDown ? '后端未连接' : '本地服务正常'"
        />

        <GlobalTaskIndicator />

        <button
          class="dock-btn wt-press"
          type="button"
          :title="`主题：${themeLabel}（点击切换）`"
          @click="cycleTheme"
        >
          {{ nextThemeLabel }}
        </button>
      </div>
    </header>

    <!-- ============ 内容舞台 ============ -->
    <main class="stage wt-scroll" ref="stageRef">
      <div class="stage__inner">
        <el-alert
          v-if="settingStore.backendDown"
          class="stage__alert"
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
</template>

<style scoped src="./AppLayout.css"></style>
