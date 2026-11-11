import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'

import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@/styles/index.css'

import App from './App.vue'
import router from './router'
import { installSkin } from '@/skins'
import {
  magneticDirective,
  revealDirective,
  revealGroupDirective,
  tiltDirective,
} from './composables/useMotion'

// 首屏先装好皮肤样式层（同步注入，早于 createApp，避免原生界面闪一下）
installSkin()

const app = createApp(App)

app.use(createPinia())
app.use(router)
app.use(ElementPlus, { locale: zhCn, size: 'default', zIndex: 2000 })

// 动效指令：滚动揭示 / 错峰分组 / 3D 倾斜 / 磁吸
app.directive('reveal', revealDirective)
app.directive('reveal-group', revealGroupDirective)
app.directive('tilt', tiltDirective)
app.directive('magnetic', magneticDirective)

// 顶层兜底：未捕获异常不应导致白屏
app.config.errorHandler = (err, _instance, info) => {
  // eslint-disable-next-line no-console
  console.error('[worktable] 未捕获异常:', err, info)
}

app.mount('#app')
