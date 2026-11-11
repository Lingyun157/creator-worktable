/**
 * 界面皮肤预设 —— 运行时注册 / 启停 / DIY 素材覆盖
 *
 * 设计要点：
 * 1. 皮肤是一整套可拆装的资源包。爱弥斯预设 = 主皮肤层（立绘、光带、HUD 外框、
 *    令牌重映射）+ 组件素材层（19 张 WebP 组件贴图）；两层合起来才算完整预设。
 * 2. 用 `?inline` 把 CSS 取成字符串，运行时写进 <style>。开关皮肤不用给上千条
 *    选择器加前缀（那会改变特异性、踩坏 Element Plus 覆盖规则），也不用刷新页面。
 * 3. 自定义预设**复用爱弥斯骨架**：骨架层保持开启，再叠一张覆盖样式表，把用户
 *    上传的素材与配色写进 `--ui-*` 变量和对应的背景规则。这样异形导航、九宫格
 *    边框、深浅色双版本等细节都不用重写，按现有素材尺寸做图即可一比一替换。
 * 4. localStorage 只做首屏缓存：后端 `system.skin` 是预设的持久化来源，
 *    `自定义皮肤/` 目录是素材的来源；后端不可用时本机选择依然生效。
 */

import { ref } from 'vue'
import aemeathBase from '@/styles/skin-aemeath.css?inline'
import aemeathUi from '@/styles/skin-aemeath-ui.css?inline'
import type { SkinAssetInfo, SkinId } from '@/types'
import {
  DEFAULT_CUSTOM_COLORS,
  SLOT_SPECS,
  type SkinCustomColors,
  type SkinSlotId,
} from './slots'

export interface SkinPreset {
  id: SkinId
  /** 设置页展示名 */
  name: string
  /** 短标签 */
  tag: string
  /** 一句话说明 */
  description: string
}

/** 预设清单。以后加新皮肤：往这里追加一项 + 注册对应 CSS 层即可。 */
export const SKIN_PRESETS: readonly SkinPreset[] = [
  {
    id: 'aemeath',
    name: '爱弥斯主题',
    tag: '角色预设',
    description: '粉紫青光谱 + 角色立绘 + 16 张组件贴图，深浅色各有独立素材。',
  },
  {
    id: 'custom',
    name: '自定义皮肤',
    tag: 'DIY',
    description: '沿用同一套 UI 骨架，逐项换成你自己上传的素材与配色。',
  },
  {
    id: 'native',
    name: '原生简洁',
    tag: '默认界面',
    description: '不加载任何角色素材，回到工作台原本的中性卡片式界面。',
  },
]

export const DEFAULT_SKIN: SkinId = 'aemeath'

/** 当前生效的预设（模块级单例，组件与 store 共用） */
export const skin = ref<SkinId>(DEFAULT_SKIN)

/** 用户上传的素材（槽位 -> 文件信息），由 useSkin.refreshCustomAssets 从后端拉取 */
export const customAssets = ref<Record<string, SkinAssetInfo>>({})
/** 自定义配色（只改品牌色相，不动背景/文字） */
export const customColors = ref<SkinCustomColors>({ ...DEFAULT_CUSTOM_COLORS })

const STORAGE_KEY = 'wt-skin'
const ASSETS_CACHE_KEY = 'wt-skin-custom-assets'
const COLORS_CACHE_KEY = 'wt-skin-custom-colors'
const STYLE_ID = 'wt-skin-aemeath'
const CUSTOM_STYLE_ID = 'wt-skin-custom'
const AEMEATH_CSS = `${aemeathBase}\n\n${aemeathUi}`

/** 原生预设下的中性站点图标（关掉皮肤后不再显示角色像素头像） */
const NATIVE_FAVICON =
  'data:image/svg+xml,' +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">' +
      '<rect width="64" height="64" rx="14" fill="#ff7a45"/>' +
      '<text x="32" y="44" font-size="34" font-family="sans-serif" font-weight="700" ' +
      'text-anchor="middle" fill="#ffffff">创</text></svg>',
  )

let styleEl: HTMLStyleElement | null = null
let customStyleEl: HTMLStyleElement | null = null

export function isSkinId(value: unknown): value is SkinId {
  return value === 'aemeath' || value === 'native' || value === 'custom'
}

function readStoredSkin(): SkinId {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return isSkinId(raw) ? raw : DEFAULT_SKIN
  } catch {
    return DEFAULT_SKIN
  }
}

function readJson<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : null
  } catch {
    return null
  }
}

function writeJson(key: string, value: unknown): void {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* 隐私模式禁用存储时不影响本次切换 */
  }
}

/** 只接受 #rrggbb，避免 localStorage 被篡改后往 CSS 里注入任意内容 */
function safeColor(value: unknown, fallback: string): string {
  return typeof value === 'string' && /^#[0-9a-fA-F]{6}$/.test(value) ? value : fallback
}

/** CSS url() 用 JSON.stringify 生成带引号的字符串，顺带完成转义 */
function q(url: string): string {
  return `url(${JSON.stringify(url)})`
}

/* ---------------- 自定义配色：整层骨架换色 ----------------
 * 骨架里除了 :root 令牌还有 45 处写死的粉/紫/青（渐变、光晕、描边）。
 * 只覆盖令牌会导致「改了主色但界面还是粉的」。皮肤 CSS 本来就是运行时字符串，
 * 干脆在注入前把这两套色板的字面量整体映射一遍：深色板用用户色，
 * 浅色板用压暗一档的用户色（白底上亮色文字会看不清）。 */

type ColorKey = keyof SkinCustomColors
interface ColorAlias {
  key: ColorKey
  /** 浅色板：需要压暗后再用 */
  light?: boolean
}

const HEX_ALIAS: Record<string, ColorAlias> = {
  // 深色板
  ff8fc4: { key: 'primary' },
  ffa9d3: { key: 'primary' },
  ffa8d2: { key: 'primary' },
  ffa2ce: { key: 'primary' },
  ff9ecb: { key: 'primary' },
  ffb3d6: { key: 'primary' },
  ffe7f3: { key: 'primary' },
  b98cff: { key: 'violet' },
  c98bff: { key: 'violet' },
  c99cff: { key: 'violet' },
  d4a0ff: { key: 'violet' },
  '6fe7ff': { key: 'cyan' },
  '7fe0ff': { key: 'cyan' },
  // 浅色板
  d6448a: { key: 'primary', light: true },
  b32c70: { key: 'primary', light: true },
  c02f77: { key: 'primary', light: true },
  c0246b: { key: 'primary', light: true },
  e8609f: { key: 'primary', light: true },
  '8b5cf6': { key: 'violet', light: true },
  '0ea5b7': { key: 'cyan', light: true },
}

const RGBA_ALIAS: Record<string, ColorAlias> = {
  '255,143,196': { key: 'primary' },
  '185,140,255': { key: 'violet' },
  '111,231,255': { key: 'cyan' },
  '214,68,138': { key: 'primary', light: true },
  '139,92,246': { key: 'violet', light: true },
  '14,165,183': { key: 'cyan', light: true },
}

function hexRgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

/** 向深墨紫 #1b1522 混合，得到浅色模式下可读的深一档色 */
function darken(hex: string): [number, number, number] {
  const [r, g, b] = hexRgb(hex)
  const amount = 0.28
  return [
    Math.round(r + (27 - r) * amount),
    Math.round(g + (21 - g) * amount),
    Math.round(b + (34 - b) * amount),
  ]
}

function recolorAemeathCss(css: string): string {
  const c = customColors.value
  const colors: Record<ColorKey, string> = {
    primary: safeColor(c.primary, DEFAULT_CUSTOM_COLORS.primary),
    violet: safeColor(c.violet, DEFAULT_CUSTOM_COLORS.violet),
    cyan: safeColor(c.cyan, DEFAULT_CUSTOM_COLORS.cyan),
  }
  const rgbOf = (key: ColorKey, light?: boolean): [number, number, number] =>
    light ? darken(colors[key]) : hexRgb(colors[key])

  let out = css.replace(/#([0-9a-fA-F]{6})\b/g, (match, hex: string) => {
    const alias = HEX_ALIAS[hex.toLowerCase()]
    if (!alias) return match
    return alias.light ? `rgb(${rgbOf(alias.key, true).join(', ')})` : colors[alias.key]
  })
  out = out.replace(
    /rgba\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*([\d.]+)\s*\)/g,
    (match, r: string, g: string, b: string, a: string) => {
      const alias = RGBA_ALIAS[`${Number(r)},${Number(g)},${Number(b)}`]
      if (!alias) return match
      const [rr, gg, bb] = rgbOf(alias.key, alias.light)
      return `rgba(${rr}, ${gg}, ${bb}, ${a})`
    },
  )
  return out
}

/** 皮肤骨架样式表只创建一次；覆盖表排在它后面，保证层叠顺序 */
function ensureStyleEls(): { base: HTMLStyleElement; custom: HTMLStyleElement } {
  if (!styleEl) {
    const el = document.createElement('style')
    el.id = STYLE_ID
    el.setAttribute('data-skin-preset', 'aemeath')
    el.textContent = AEMEATH_CSS
    document.head.appendChild(el)
    styleEl = el
  }
  if (!customStyleEl) {
    const el = document.createElement('style')
    el.id = CUSTOM_STYLE_ID
    el.setAttribute('data-skin-preset', 'custom')
    document.head.appendChild(el)
    customStyleEl = el
  }
  return { base: styleEl, custom: customStyleEl }
}

/**
 * 生成自定义覆盖层 CSS。
 * 组件贴图走 `--ui-*` 变量（skin-aemeath-ui.css 的 :root 定义），
 * 大图与角标走专用规则；选择器都带 data-skin='custom' 以压过骨架的同名规则。
 */
function buildCustomCss(): string {
  const c = customColors.value
  const primary = safeColor(c.primary, DEFAULT_CUSTOM_COLORS.primary)
  const violet = safeColor(c.violet, DEFAULT_CUSTOM_COLORS.violet)
  const cyan = safeColor(c.cyan, DEFAULT_CUSTOM_COLORS.cyan)
  const mix = (color: string, pct: number) => `color-mix(in srgb, ${color} ${pct}%, transparent)`
  const shade = (hex: string) => `rgb(${darken(hex).join(', ')})`

  const tokenRule = (selector: string, p: string, v: string, c: string) =>
    `${selector}{` +
    `--brand-primary:${p};` +
    `--brand-primary-strong:${p};` +
    `--brand-primary-soft:${mix(p, 14)};` +
    `--brand-primary-fade:${mix(p, 7)};` +
    `--brand-violet:${v};` +
    `--brand-cyan:${c};` +
    `--brand-gradient:linear-gradient(120deg,${p} 0%,${v} 58%,${c} 100%);` +
    `--brand-gradient-soft:linear-gradient(120deg,${mix(p, 16)} 0%,${mix(v, 12)} 60%,${mix(c, 8)} 100%);` +
    `}`

  const rules: string[] = [
    tokenRule("html[data-skin='custom']", primary, violet, cyan),
    // 白底上直接用用户挑的亮色会出现白字白底；浅色模式统一压暗一档
    tokenRule(
      "html:not(.dark)[data-skin='custom']",
      shade(primary),
      shade(violet),
      shade(cyan),
    ),
  ]

  const assetUrl = (id: SkinSlotId): string | undefined => customAssets.value[id]?.url

  // 组件贴图：替换骨架里的 --ui-* 变量即可，不用碰任何布局规则
  for (const spec of SLOT_SPECS) {
    const url = spec.cssVar ? assetUrl(spec.id) : undefined
    if (url && spec.cssVar) {
      rules.push(`html[data-skin='custom']{${spec.cssVar}:${q(url)};}`)
    }
  }

  // 大图：只换 background-image，保留骨架的 contain / 位置 / 渐隐层级
  const hero = assetUrl('hero-character')
  if (hero) {
    rules.push(`html[data-skin='custom'] .dashboard .hero.hero::after{background-image:${q(hero)};}`)
  }
  const rays = assetUrl('hero-rays')
  if (rays) {
    rules.push(`html[data-skin='custom'] .dashboard::before{background-image:${q(rays)};}`)
  }
  const frameDark = assetUrl('panel-frame')
  const frameLight = assetUrl('panel-frame-light') ?? frameDark
  if (frameDark) {
    rules.push(
      `html.dark[data-skin='custom'] .dashboard .hero.hero::before{background:${q(frameDark)} center / 100% 100% no-repeat;}`,
    )
  }
  if (frameLight) {
    rules.push(
      `html:not(.dark)[data-skin='custom'] .dashboard .hero.hero::before{background:${q(frameLight)} left top / 100% 100% no-repeat;}`,
    )
  }
  const mark = assetUrl('brand-mark')
  if (mark) {
    rules.push(
      `html[data-skin='custom'] .sidebar .sidebar__beacon.sidebar__beacon{background-image:${q(mark)};}`,
    )
  }

  return rules.join('\n')
}

/**
 * 素材 / 配色变更后重建两张样式表（不必切预设、不必刷新页面）。
 * 注意：改写 style.textContent 后部分浏览器会把 disabled 复位，
 * 所以每次都必须重新声明 enabled 状态，不能只在 applySkin 里设一次。
 */
export function refreshCustomSkin(): void {
  const { base, custom } = ensureStyleEls()
  const customOn = skin.value === 'custom'
  const baseOn = skin.value === 'aemeath' || customOn

  base.textContent = customOn ? recolorAemeathCss(AEMEATH_CSS) : AEMEATH_CSS
  custom.textContent = buildCustomCss()

  base.disabled = !baseOn
  base.media = baseOn ? 'all' : 'not all'
  custom.disabled = !customOn
  custom.media = customOn ? 'all' : 'not all'
  applyFavicon(skin.value)
}

export function setCustomAssets(assets: Record<string, SkinAssetInfo>): void {
  customAssets.value = assets ?? {}
  writeJson(ASSETS_CACHE_KEY, customAssets.value)
  refreshCustomSkin()
}

export function setCustomColors(colors: Partial<SkinCustomColors>): void {
  customColors.value = {
    primary: safeColor(colors.primary, DEFAULT_CUSTOM_COLORS.primary),
    violet: safeColor(colors.violet, DEFAULT_CUSTOM_COLORS.violet),
    cyan: safeColor(colors.cyan, DEFAULT_CUSTOM_COLORS.cyan),
  }
  writeJson(COLORS_CACHE_KEY, customColors.value)
  refreshCustomSkin()
}

/**
 * 取某个槽位当前应显示的图片地址。
 * 自定义预设下优先用上传图；没上传 / 其他预设一律回落到内置爱弥斯素材，
 * 这样骨架上的组件永远有图可用，不会出现空白框。
 */
export function skinAssetUrl(slot: SkinSlotId): string {
  const spec = SLOT_SPECS.find((s) => s.id === slot)
  const fallback = spec ? `/art/${spec.defaultFile}` : ''
  if (skin.value !== 'custom') return fallback
  return customAssets.value[slot]?.url ?? fallback
}

/** 站点图标随预设切换；原始 href 记在节点上，切回时原样还原 */
function applyFavicon(id: SkinId): void {
  const links = document.querySelectorAll<HTMLLinkElement>('link[rel="icon"]')
  const original = (link: HTMLLinkElement) => {
    if (!link.dataset.wtOriginalHref) {
      link.dataset.wtOriginalHref = link.getAttribute('href') ?? ''
    }
    return link.dataset.wtOriginalHref
  }
  const customMark = customAssets.value['brand-mark']?.url
  links.forEach((link) => {
    const base = original(link)
    if (id === 'native') link.href = NATIVE_FAVICON
    else if (id === 'custom' && customMark) link.href = customMark
    else link.href = base
  })
}

/**
 * 应用预设：写 DOM 标记 + 开关两张样式表 + 落首屏缓存。
 * 这是纯函数式的视觉动作，不碰后端；持久化由 settingStore.saveSkin 负责。
 */
export function applySkin(id: SkinId): void {
  const next = isSkinId(id) ? id : DEFAULT_SKIN
  document.documentElement.dataset.skin = next
  skin.value = next
  try {
    localStorage.setItem(STORAGE_KEY, next)
  } catch {
    /* 隐私模式禁用存储时不影响本次切换 */
  }
  // custom 复用爱弥斯骨架（换色后）再叠一层素材覆盖
  refreshCustomSkin()
}

/** 首屏引导：在 createApp 之前调用，避免先渲染原生界面再跳成皮肤 */
export function installSkin(): void {
  const cachedAssets = readJson<Record<string, SkinAssetInfo>>(ASSETS_CACHE_KEY)
  if (cachedAssets) customAssets.value = cachedAssets
  const cachedColors = readJson<Partial<SkinCustomColors>>(COLORS_CACHE_KEY)
  if (cachedColors) {
    customColors.value = {
      primary: safeColor(cachedColors.primary, DEFAULT_CUSTOM_COLORS.primary),
      violet: safeColor(cachedColors.violet, DEFAULT_CUSTOM_COLORS.violet),
      cyan: safeColor(cachedColors.cyan, DEFAULT_CUSTOM_COLORS.cyan),
    }
  }
  applySkin(readStoredSkin())
}
