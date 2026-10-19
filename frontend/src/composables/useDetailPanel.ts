/**
 * 右侧详情面板（工作台三栏布局）：
 * 全局单例状态，任意页面可打开素材详情；LibraryView 注册 onChange
 * 以便面板内编辑/删除后刷新列表。
 */
import { reactive } from 'vue'
import type { Material } from '@/types'

interface DetailState {
  open: boolean
  material: Material | null
  /** 面板内数据变更后的回调（由持有列表的页面注册） */
  onChange: (() => void) | null
}

const state = reactive<DetailState>({
  open: false,
  material: null,
  onChange: null,
})

export function useDetailPanel(): DetailState {
  return state
}

export function openDetail(material: Material) {
  state.material = material
  state.open = true
}

export function closeDetail() {
  state.open = false
}
