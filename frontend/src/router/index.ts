/**
 * 路由表（PRD 4.1：左侧导航六项固定）
 *
 * 采用 hash 模式：生产构建由后端以静态目录托管，hash 模式可确保
 * 任意页面刷新都不会 404，也不会出现白屏。
 */
import { createRouter, createWebHashHistory, type RouteRecordRaw } from 'vue-router'

export interface NavMeta {
  title: string
  icon: string
  order: number
  /** 是否显示在侧边栏 */
  nav: boolean
}

declare module 'vue-router' {
  interface RouteMeta extends Partial<NavMeta> {}
}

const routes: RouteRecordRaw[] = [
  {
    path: '/',
    name: 'dashboard',
    component: () => import('@/views/DashboardView.vue'),
    meta: { title: '首页', icon: 'HomeFilled', order: 1, nav: true },
  },
  {
    path: '/download',
    name: 'download',
    component: () => import('@/views/DownloadView.vue'),
    meta: { title: '视频下载', icon: 'Download', order: 2, nav: true },
  },
  {
    path: '/materials',
    name: 'materials',
    component: () => import('@/views/LibraryView.vue'),
    meta: { title: '素材库', icon: 'Files', order: 3, nav: true },
  },
  {
    path: '/tools',
    name: 'tools',
    component: () => import('@/views/ToolsView.vue'),
    meta: { title: '创作工具', icon: 'MagicStick', order: 4, nav: true },
  },
  {
    path: '/tools/frames',
    name: 'frame-studio',
    component: () => import('@/views/FrameStudioView.vue'),
    meta: { title: '帧工坊', icon: 'Film', order: 4.1, nav: false },
  },
  {
    path: '/tools/douyin',
    name: 'douyin-cli',
    component: () => import('@/views/DouyinCliView.vue'),
    meta: { title: '抖音CLI', icon: 'VideoCamera', order: 4.2, nav: false },
  },
  {
    path: '/agent',
    name: 'agent',
    component: () => import('@/views/AgentView.vue'),
    meta: { title: 'AI 成片', icon: 'Film', order: 5, nav: true },
  },
  {
    path: '/research',
    name: 'research',
    component: () => import('@/views/ResearchView.vue'),
    meta: { title: '智能研究', icon: 'DataAnalysis', order: 5.1, nav: true },
  },
  {
    path: '/records',
    name: 'records',
    component: () => import('@/views/RecordsView.vue'),
    meta: { title: '下载记录', icon: 'List', order: 6, nav: true },
  },
  {
    path: '/settings',
    name: 'settings',
    component: () => import('@/views/SettingsView.vue'),
    meta: { title: '设置', icon: 'Setting', order: 7, nav: true },
  },
  {
    path: '/:pathMatch(.*)*',
    name: 'not-found',
    component: () => import('@/views/NotFoundView.vue'),
    meta: { title: '页面不存在', nav: false },
  },
]

const router = createRouter({
  history: createWebHashHistory(),
  routes,
  scrollBehavior: () => ({ top: 0 }),
})

router.afterEach((to) => {
  const title = to.meta?.title
  document.title = title ? `${title} · 创作者多功能工作台` : '创作者多功能工作台'
})

export default router
