/**
 * 侧栏导航图标（爱弥斯 / 自定义皮肤预设使用）
 *
 * 图源：C:\Users\20800\Pictures\图标 下的 6 张手绘插画，
 * 由 tools/prepare-nav-icons.py 统一裁边、居中、转 WebP 输出到
 * frontend/public/art/ui/nav-icon-1..6.webp。
 *
 * 七项导航对应六张图，末项复用一张（用户明确无需考虑语义匹配）。
 * 「原生简洁」预设不读这张表，仍用 router meta.icon 指向的 Element Plus 图标。
 */

const PREFIX = '/art/ui/'

export const NAV_ICON_IMAGES: Readonly<Record<string, string>> = {
  '/': `${PREFIX}nav-icon-1.webp`,
  '/download': `${PREFIX}nav-icon-2.webp`,
  '/materials': `${PREFIX}nav-icon-3.webp`,
  '/tools': `${PREFIX}nav-icon-4.webp`,
  '/agent': `${PREFIX}nav-icon-5.webp`,
  '/records': `${PREFIX}nav-icon-6.webp`,
  '/settings': `${PREFIX}nav-icon-1.webp`,
}

/** 新增路由忘记配图时给个兜底，避免出现空白图标位 */
export function navIconSrc(path: string): string {
  return NAV_ICON_IMAGES[path] ?? `${PREFIX}nav-icon-6.webp`
}
