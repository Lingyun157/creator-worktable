/**
 * 皮肤切换的组件侧入口。
 *
 * 与 core 分开是为了避免循环依赖：settingStore 需要 core.applySkin 来同步后端值，
 * 而组件切换时又需要 store 做静默持久化、需要 API 拉素材清单。
 */
import { ref } from 'vue'
import type { SkinAssetInfo, SkinId } from '@/types'
import { skinApi } from '@/api'
import { useSettingStore } from '@/stores'
import {
  applySkin,
  customAssets,
  customColors,
  setCustomAssets,
  setCustomColors,
  SKIN_PRESETS,
  skin,
} from './core'
import {
  DEFAULT_CUSTOM_COLORS,
  SKIN_IMAGE_TYPES,
  SKIN_MAX_BYTES,
  SLOT_SPECS,
  type SkinColorSpec,
  type SkinSlotId,
} from './slots'

/** 素材目录路径（模块级共享，设置页多个组件都要显示） */
const customDir = ref('')

export function useSkin() {
  const settingStore = useSettingStore()

  /** 切换预设：视觉立即生效，落库异步进行（后端不可用时静默降级为本机选择） */
  function setSkin(id: SkinId): void {
    applySkin(id)
    void settingStore.saveSkin(id)
  }

  /** 顶栏快捷循环：爱弥斯 → 自定义 → 原生简洁 → 爱弥斯 */
  function toggleSkin(): SkinId {
    const order: SkinId[] = ['aemeath', 'custom', 'native']
    const idx = order.indexOf(skin.value)
    const next = order[(idx + 1) % order.length]
    setSkin(next)
    return next
  }

  function presetName(id: SkinId): string {
    return SKIN_PRESETS.find((p) => p.id === id)?.name ?? id
  }

  /* ---------------- 自定义素材 ---------------- */

  /** 从后端实时扫盘刷新素材表；后端不可用时保留 localStorage 缓存 */
  async function refreshCustomAssets(): Promise<void> {
    try {
      const data = await skinApi.assets()
      setCustomAssets(data.assets ?? {})
      customDir.value = data.dir ?? ''
    } catch {
      // 静默：离线时骨架仍能用内置素材，不打断界面
    }
  }

  /** 返回上传后的文件信息，供设置页提示「实际尺寸 ≠ 建议尺寸」 */
  async function uploadAsset(slot: SkinSlotId, file: File): Promise<SkinAssetInfo | undefined> {
    if (!SKIN_IMAGE_TYPES.includes(file.type as (typeof SKIN_IMAGE_TYPES)[number])) {
      throw new Error('仅支持 PNG / WebP / JPG 图片')
    }
    if (file.size > SKIN_MAX_BYTES) throw new Error('单张图片不能超过 12MB')
    if (!SLOT_SPECS.some((s) => s.id === slot)) throw new Error('未知的素材槽位')

    const data = await skinApi.upload(slot, file)
    setCustomAssets(data.assets ?? {})
    customDir.value = data.dir ?? customDir.value
    // 尺寸不符不拦下（用户可能有意做不同比例），交给设置页提示
    return data.assets?.[slot]
  }

  async function removeAsset(slot: SkinSlotId): Promise<void> {
    const data = await skinApi.remove(slot)
    setCustomAssets(data.assets ?? {})
  }

  /* ---------------- 自定义配色 ---------------- */

  function setColor(id: SkinColorSpec['id'], value: string): void {
    setCustomColors({ ...customColors.value, [id]: value })
  }

  function resetColors(): void {
    setCustomColors({ ...DEFAULT_CUSTOM_COLORS })
  }

  return {
    skin,
    presets: SKIN_PRESETS,
    setSkin,
    toggleSkin,
    presetName,
    customAssets,
    customColors,
    customDir,
    refreshCustomAssets,
    uploadAsset,
    removeAsset,
    setColor,
    resetColors,
  }
}
