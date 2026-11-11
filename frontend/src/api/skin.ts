/**
 * 自定义皮肤素材接口（后端实时扫盘 + 上传 / 删除）
 */
import { api } from './http'
import type { SkinAssetsResult } from '@/types/skin'

export const skinApi = {
  /** 素材清单；后端未启动时静默降级，不弹错误提示 */
  assets: () => api.get<SkinAssetsResult>('/skin/assets', undefined, { silent: true }),

  /** 上传一张图覆盖指定槽位 */
  upload: (slot: string, file: File) => {
    const form = new FormData()
    form.append('slot', slot)
    form.append('file', file)
    return api.post<SkinAssetsResult>('/skin/upload', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
  },

  /** 删除指定槽位，恢复内置爱弥斯素材 */
  remove: (slot: string) => api.delete<SkinAssetsResult>(`/skin/asset/${slot}`),
}
