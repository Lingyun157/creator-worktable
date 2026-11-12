/**
 * 自定义皮肤素材规格（DIY 清单）
 *
 * 尺寸不是我拍脑袋定的：全部对齐 frontend/public/art/ 下现有爱弥斯素材的
 * 真实像素值。自定义皮肤复用爱弥斯的 CSS 骨架，只把图与配色换掉，
 * 所以按同样尺寸做图就能一比一替换，不会变形、不会溢出。
 *
 * 槽位 id 必须与 backend/app/api/v1/skin.py 的 SLOT_IDS 完全一致。
 */

export type SkinSlotId =
  | 'global-bg'
  | 'sidebar-bg'
  | 'hero-character'
  | 'hero-rays'
  | 'panel-frame'
  | 'panel-frame-light'
  | 'nav-active'
  | 'nav-idle'
  | 'btn-primary'
  | 'btn-secondary'
  | 'title-chip'
  | 'card-frame'
  | 'brand-mark'
  | 'bgm-icon'

export type SkinSlotGroup = '大图与氛围' | '组件贴图' | '图标'

export interface SkinSlotSpec {
  id: SkinSlotId
  label: string
  group: SkinSlotGroup
  /** 建议像素尺寸（与内置素材一致） */
  width: number
  height: number
  /** 用在哪儿 */
  usage: string
  /** 制图注意点 */
  hint: string
  /** 对应内置素材文件名，方便用户直接照着改 */
  defaultFile: string
  /** 组件贴图通过覆盖这个 CSS 变量生效；大图则走专用规则 */
  cssVar?: string
  /** 是否可选（未上传时自动沿用内置爱弥斯素材） */
  optional?: boolean
}

export const SLOT_GROUPS: readonly SkinSlotGroup[] = ['大图与氛围', '组件贴图', '图标']

export const SLOT_SPECS: readonly SkinSlotSpec[] = [
  {
    id: 'global-bg',
    label: '全站背景底图',
    group: '大图与氛围',
    width: 1600,
    height: 1000,
    usage: '全站 fixed 背景，叠在三层环境光渐变之上，cover 铺满视口',
    hint: '透明底、极低不透明度（alpha 上限约 22%）；中心必须留白，装饰集中在右下与底边，别压正文',
    defaultFile: 'global-bg.webp',
    cssVar: '--art-global-bg',
  },
  {
    id: 'sidebar-bg',
    label: '侧栏背景底图',
    group: '大图与氛围',
    width: 248,
    height: 1024,
    usage: '左侧栏（248px 宽），248×1024 纵向平铺，叠在侧栏渐变之上',
    hint: '透明底；中段 y=200~800 必须留白给导航文字，装饰放顶部与底部；宽度与侧栏一致不会拉伸',
    defaultFile: 'sidebar-bg.webp',
    cssVar: '--art-sidebar-bg',
  },
  {
    id: 'hero-character',
    label: '首页主视觉立绘',
    group: '大图与氛围',
    width: 1280,
    height: 655,
    usage: '首页首屏右侧，宽约 54%、最大 720px，贴右下角 contain 显示',
    hint: '透明底 PNG / WebP；主体靠右下，左上留空给标题文字；窄屏（<960px）会自动隐藏',
    defaultFile: 'hero-character.webp',
  },
  {
    id: 'hero-rays',
    label: '首屏氛围光带',
    group: '大图与氛围',
    width: 1400,
    height: 700,
    usage: '首屏面板上方，宽 min(1240px, 容器+48px)、高 452px，100% 100% 铺满',
    hint: '透明底、低不透明度；图片底边请做渐隐，压进面板后不会出现硬切线',
    defaultFile: 'hero-rays.webp',
  },
  {
    id: 'panel-frame',
    label: '深色面板外框',
    group: '大图与氛围',
    width: 1600,
    height: 654,
    usage: '首屏 HUD 外框，100% 100% 拉伸到 hero 四周外扩 16~22px',
    hint: '中心必须留空（只画边框与四角晶体），比例约 2.45:1；深色主题生效',
    defaultFile: 'panel-frame.webp',
  },
  {
    id: 'panel-frame-light',
    label: '浅色面板外框',
    group: '大图与氛围',
    width: 1600,
    height: 654,
    usage: '同上，但只在浅色主题下生效',
    hint: '可选。深色底图放白界面会脏，建议做「保留色相、反转明度」的浅色版；不上传则沿用深色版',
    defaultFile: 'panel-frame-light.webp',
    optional: true,
  },
  {
    id: 'nav-active',
    label: '侧栏选中态',
    group: '组件贴图',
    width: 296,
    height: 86,
    usage: '左侧导航选中项底图，100% 100% 拉伸',
    hint: '两端斜切水晶尖角、四角斜切；不要用圆角矩形，文字区域留白，字色由 --ui-ink 固定',
    defaultFile: 'ui/ui-nav-active.webp',
    cssVar: '--ui-nav-active',
  },
  {
    id: 'nav-idle',
    label: '侧栏悬停态',
    group: '组件贴图',
    width: 298,
    height: 81,
    usage: '左侧导航未选中 / 悬停时的微光底图',
    hint: '低亮度冰色， hover 时才显示，别压过选中态',
    defaultFile: 'ui/ui-nav-idle.webp',
    cssVar: '--ui-nav-idle',
  },
  {
    id: 'btn-primary',
    label: '主按钮底图',
    group: '组件贴图',
    width: 261,
    height: 102,
    usage: '全局主要操作按钮（渐变磁贴除外）',
    hint: '亮面素材；按钮文字会被固定成深梅紫，请保证中央区域够亮',
    defaultFile: 'ui/ui-btn-primary.webp',
    cssVar: '--ui-btn-primary',
  },
  {
    id: 'btn-secondary',
    label: '次按钮底图',
    group: '组件贴图',
    width: 268,
    height: 86,
    usage: '全局次要按钮 / 幽灵按钮',
    hint: '比主按钮更淡，避免和主按钮抢视觉',
    defaultFile: 'ui/ui-btn-secondary.webp',
    cssVar: '--ui-btn-secondary',
  },
  {
    id: 'title-chip',
    label: '顶栏标题胶囊',
    group: '组件贴图',
    width: 295,
    height: 140,
    usage: '顶栏面包屑 / 页面眉题背景',
    hint: '内部镂空或低对比，文字要能读清',
    defaultFile: 'ui/ui-title-chip.webp',
    cssVar: '--ui-title-chip',
  },
  {
    id: 'card-frame',
    label: '卡片描边框',
    group: '组件贴图',
    width: 277,
    height: 121,
    usage: '内容卡片氛围描边（九宫格 / 低透明度叠加）',
    hint: '内部镂空，只留描边与角饰；容器比例各异，会被拉伸',
    defaultFile: 'ui/ui-card-frame.webp',
    cssVar: '--ui-card-frame',
  },
  {
    id: 'brand-mark',
    label: '品牌角标',
    group: '图标',
    width: 256,
    height: 256,
    usage: '侧栏左上角信标，显示时缩到 34×34；同时用作自定义皮肤下的站点图标',
    hint: '方形透明底，主体居中且在小尺寸下仍可辨识',
    defaultFile: 'brand-mark.png',
  },
  {
    id: 'bgm-icon',
    label: '音乐播放器图标',
    group: '图标',
    width: 192,
    height: 159,
    usage: '右上角 BGM 按钮（36×36）与展开面板（42×42）',
    hint: '透明底、contain 居中；横向偏宽也可以，但别把主体切到边缘',
    defaultFile: 'bgm-aemeath.webp',
  },
]

/** 配色槽：只改品牌色相，不碰背景/文字，避免用户在浅色模式下做出白字白底 */
export interface SkinColorSpec {
  id: 'primary' | 'violet' | 'cyan'
  label: string
  hint: string
  defaultColor: string
}

export const COLOR_SPECS: readonly SkinColorSpec[] = [
  { id: 'primary', label: '主色', hint: '按钮、链接、选中态、进度环', defaultColor: '#ff8fc4' },
  { id: 'violet', label: '渐变副色', hint: '品牌渐变中段、按钮渐变终点', defaultColor: '#b98cff' },
  { id: 'cyan', label: '点缀色', hint: '渐变末端、四角晶体高光', defaultColor: '#6fe7ff' },
]

export type SkinCustomColors = Record<SkinColorSpec['id'], string>

export const DEFAULT_CUSTOM_COLORS: SkinCustomColors = {
  primary: '#ff8fc4',
  violet: '#b98cff',
  cyan: '#6fe7ff',
}

export const SLOT_IDS: readonly SkinSlotId[] = SLOT_SPECS.map((s) => s.id)

/** 上传时前端也要做一次尺寸/类型预检，避免把明显不对的图丢给后端 */
export const SKIN_IMAGE_TYPES = ['image/png', 'image/webp', 'image/jpeg'] as const
export const SKIN_MAX_BYTES = 12 * 1024 * 1024
