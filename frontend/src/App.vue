<script setup lang="ts">
/**
 * 应用根组件：初始化设置 / 健康探测 / WebSocket，渲染整体布局
 */
import { computed, onMounted, onUnmounted } from 'vue'
import AppLayout from '@/layouts/AppLayout.vue'
import DisclaimerDialog from '@/components/DisclaimerDialog.vue'
import GlobalDropLayer from '@/components/GlobalDropLayer.vue'
import ImportDrawer from '@/components/ImportDrawer.vue'
import { useImportStore, useSettingStore, useTaskStore } from '@/stores'
import { useSkin } from '@/skins'

const settingStore = useSettingStore()
const taskStore = useTaskStore()
const importStore = useImportStore()
const { refreshCustomAssets } = useSkin()

/** 全局导入抽屉：任意页面拖入文件 / 素材库点击「导入」都会打开同一个实例 */
const importVisible = computed({
  get: () => importStore.visible,
  set: (open: boolean) => (open ? importStore.open() : importStore.close()),
})

let healthTimer: ReturnType<typeof setInterval> | null = null

onMounted(async () => {
  // 主题先应用，避免闪烁
  settingStore.applyTheme()
  settingStore.watchSystemTheme()

  // 并行初始化：设置 / 健康 / 自定义皮肤素材 不阻塞 UI
  await Promise.allSettled([
    settingStore.loadSettings(),
    settingStore.loadHealth(),
    refreshCustomAssets(),
  ])

  // WebSocket 实时任务推送
  taskStore.connect()
  // 兜底拉一次活跃任务，防止连接建立前已有任务在跑
  void taskStore.fetchActive()

  // 每 60s 复查一次后端可用性，后端恢复后自动消除告警条
  healthTimer = setInterval(() => {
    void settingStore.loadHealth()
  }, 60_000)
})

onUnmounted(() => {
  if (healthTimer) clearInterval(healthTimer)
  taskStore.disconnect()
})
</script>

<template>
  <AppLayout>
    <router-view v-slot="{ Component }">
      <transition name="fade-slide" mode="out-in">
        <component :is="Component" />
      </transition>
    </router-view>
  </AppLayout>

  <ImportDrawer v-model="importVisible" />
  <GlobalDropLayer />
  <DisclaimerDialog />
</template>
