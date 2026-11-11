/** 自定义皮肤素材接口出参 */
export interface SkinAssetInfo {
  name: string
  url: string
  size: number
  mtime: number
  width: number
  height: number
}

export interface SkinAssetsResult {
  /** 素材目录绝对路径，用户可直接把图丢进去 */
  dir: string
  assets: Record<string, SkinAssetInfo>
  /** 上传 / 删除接口回带的槽位 */
  slot?: string
  /** 删除接口回带的删除数量 */
  removed?: number
}
