# UI 换肤素材规格书 · 鸣潮「爱弥斯」风格

> 这份文档是给「出图的人」看的施工图，不是风格赏析。
> 每一项都对应代码里一个真实存在的位置，按规格交付即可直接接入，不需要返工。

---

## 0. 一句话说清方向

**取爱弥斯的「光」与「材质」，不取她的「形」。**

角色立绘直接铺进界面有两个问题：一是版权风险，二是视觉压过内容——用户是来管理素材的，不是来看画的。所以整套 UI 只从爱弥斯身上提炼三样东西：

1. **粉→紫→青的光谱**（头发粉 → 飘带紫 → 电子青）
2. **白色太空服的洁净感**（大面积留白 + 细金线）
3. **电子幽灵的故障质感**（数字噪点、扫描线、瞬时错位）

角色形象只出现在**首页主视觉 1 处**，且做成"从光里浮出来"的半透明形态，不抢主体。

---

## 1. 设计令牌（我已定好，出图请严格按这个色值）

### 深色主题（默认）

| 用途 | 色值 | 说明 |
|---|---|---|
| 页面底色 | `#0A0C14` | 深宇宙黑，带一点蓝，不能纯黑 |
| 面板 | `#12162A` | 卡片/侧边栏 |
| 次级面板 | `#1A1F38` | 悬浮层、输入框 |
| 主色（爱弥斯粉） | `#FF7DB4` | 主按钮、激活态 |
| 电子青 | `#6FE7FF` | 数据、链接、发光描边 |
| 金线 | `#FFD98A` | 完成态、荣誉、分隔线点缀 |
| 薄荷 | `#8AF0D0` | 成功提示（取自臂环） |
| 主文字 | `#F2F4FF` | |
| 次文字 | `rgba(226,232,255,.62)` | |
| 描边 | `rgba(163,190,255,.14)` | 极淡，靠光而不是线分隔 |

品牌渐变（最重要的一处识别点）：

```
linear-gradient(135deg, #FF7DB4 0%, #B98CFF 50%, #6FE7FF 100%)
```

### 浅色主题

| 用途 | 色值 |
|---|---|
| 页面底色 | `#F6F4FA`（雾白，微粉） |
| 面板 | `#FFFFFF` |
| 主色 | `#F0568F`（加深，保证白底对比度 ≥ 4.5:1） |
| 电子青 | `#12A6C4` |
| 主文字 | `#191B2A` |

> **出图硬约束**：所有素材请按深色主题出，浅色主题由代码做色相映射。这样你只需要出一套，维护成本减半。

---

## 2. 素材清单总表

优先级：**P0 = 没它换不了肤**，P1 = 明显提升质感，P2 = 可选。

| # | 文件名 | 尺寸 | 格式 | 用途（代码位置） | 优先级 |
|---|---|---|---|---|---|
| A1 | `logo-mark.png` | 512×512 | PNG 透明 | 侧边栏品牌标 | P0 |
| A2 | `favicon.svg` | 矢量 | SVG | 浏览器标签 | P0 |
| A3 | `app-icon.png` | 1024×1024 | PNG | 打包 exe 图标 | P1 |
| B1 | `hero-aemeath.png` | 2400×1600 | PNG 透明 | 首页主视觉 | P0 |
| B2 | `hero-bg.jpg` | 2560×1440 | JPG | 首页背景层 | P0 |
| B3 | `sidebar-bg.jpg` | 800×2400 | JPG | 侧边栏背景 | P1 |
| C1 | `empty-library.png` | 800×600 | PNG 透明 | 素材库空态 | P0 |
| C2 | `empty-records.png` | 800×600 | PNG 透明 | 下载记录空态 | P0 |
| C3 | `empty-tasks.png` | 800×600 | PNG 透明 | 任务队列空态 | P0 |
| C4 | `empty-search.png` | 800×600 | PNG 透明 | 搜索无结果 | P1 |
| C5 | `empty-agent.png` | 800×600 | PNG 透明 | 智能成片未开始 | P1 |
| C6 | `empty-error.png` | 800×600 | PNG 透明 | 加载失败 | P1 |
| D1 | `noise.png` | 512×512 | PNG 可平铺 | 全站噪点叠加 | P0 |
| D2 | `scanline.png` | 512×512 | PNG 可平铺 | 故障扫描线 | P2 |
| E1 | `cover-placeholder.png` | 1280×720 | JPG | 横版无封面兜底 | P1 |
| E2 | `cover-placeholder-v.png` | 720×1280 | JPG | 竖版无封面兜底 | P1 |
| F1 | 字体文件 | — | WOFF2 | 标题字重（见 §6） | P0 |

**总计 15 张图 + 1 套字体。**

---

## 3. 逐项提示词

### 先看一张参考样张

![主视觉参考样张](ui-kit-sample/hero-aemeath-参考样张.png)

这张是直接用下面 B1 的提示词跑的，可以当基准看方向：粉发、白金太空服、金线、
光环头饰、粉紫青渐变飘带、粒子溶解、故障碎片都在，和 §1 的色板能对上。

但它同时暴露了三个问题，你正式出图时要避开：

1. **别指望一次出透明底**。明确写了 `transparent background`，模型还是给了深色底。
   要么后期抠图，要么接受带背景、在代码里用 `mix-blend-mode: screen` 融合
   （深底压在深色主题上几乎看不出边界，反而比抠图毛边更干净）
2. **留意工具水印**。样张右下角有生成工具的标记，正式素材必须用无水印导出
3. **构图别太满**。这张主体占满了画面，做成 UI 主视觉必须留出 40% 空白放标题和按钮，
   提示词里要写死 `generous negative space on the left`

> 通用设置：**风格强度不要拉满**（0.55~0.7），拉满会出游戏 CG 味，做 UI 背景太吵。
> 每条的负面词都相同，见 §4，不要省。

### A1 · 品牌标 `logo-mark.png`

一张极简的符号，不是插画。建议用 AI 出「形」，再用矢量工具重描——位图 logo 在侧边栏会糊。

```
minimalist app logo mark, abstract crest combining a four-pointed star and a
broken cherry-blossom petal outline, single continuous line structure, glowing
pink-to-cyan gradient stroke on pure black background, faint digital glitch
offset on the left edge, holographic ring fragment behind, geometric precision,
centered composition, flat vector aesthetic, no text, no letters,
high contrast, crisp edges
```

中文要点：四角星和碎花瓣合成一个符号，粉到青的渐变描边，左缘有一道轻微错位，背后半圈全息环。**不要文字**。

### A2 · favicon

把 A1 缩到 32×32 仍然可辨的版本。直接由 A1 手工简化，不必单独出图。

### A3 · 应用图标 `app-icon.png`

```
app icon, rounded square, deep space navy gradient background (#0A0C14 to #12162A),
centered four-pointed star with pink-to-cyan gradient, thin golden orbit ring
tilted 20 degrees, subtle holographic particles, soft inner glow, flat and clean,
no text, no character, iOS app icon style, high detail at 1024px
```

### B1 · 首页主视觉 `hero-aemeath.png`（**最关键的一张**）

要求：**半透明、从光里浮现、只到腰、右侧留白**。目的是当画面元素用，不是当壁纸。

```
ethereal half-body figure emerging from light and digital static, young woman with
extra-long pale pink hair flowing upward as if weightless, white futuristic
spacesuit with fine gold line accents, translucent holographic ribbons in
lavender-to-cyan gradient, faint floating ring headpiece with a small pink
four-pointed star, chest core glowing soft pink, sleeves trailing electronic
fire wisps, body dissolving into particles at the edges, digital glitch
fragments around silhouette, no face detail focus, backlit rim light, deep
transparent background, cinematic volumetric glow, soft bloom, high key
```

中文要点：
- 半身、正面偏 3/4 侧面
- 头发向上飘散（失重感）
- 轮廓边缘"溶解成粒子"，方便代码里与深色底融合
- **背景必须透明**，不要给我一张带背景的画
- 五官不必精细（会缩小到 600px 高，细节浪费）

### B2 · 首页背景 `hero-bg.jpg`

```
abstract dark sci-fi background, deep space navy (#0A0C14) base, faint horizontal
data streams and particle dust, one large soft pink-to-cyan light bloom in the
upper right corner, extremely subtle hexagonal grid overlay at 4% opacity,
heavy vignette on all edges, no focal subject, no text, no character, minimal
contrast, designed to sit behind UI content without competing
```

中文要点：**极低对比**。判断标准——把这张图缩略图看完，你不该记得它画了什么。亮部只在上右角一处。

### B3 · 侧边栏背景 `sidebar-bg.jpg`

```
vertical dark gradient texture, #0A0C14 to #12162A, one thin diagonal beam of
pale pink light at 8% opacity crossing from top-left, ultra-fine noise grain,
almost solid black, no objects, no text
```

---

### C1 `empty-library.png` — 素材库为空

空状态插画的统一规则：**单一物件 + 悬浮 + 底部柔和光晕**，构图居中偏下，上方留出文字空间。

```
minimal 3D illustration, a single floating translucent data cube made of glowing
pink and cyan wireframe edges, tilted 15 degrees, small golden four-pointed
star hovering above it, soft pink glow pool beneath, deep transparent background,
clean studio lighting, rounded soft geometry, no text, no character, centered
composition, generous negative space on top
```

### C2 `empty-records.png` — 下载记录为空

```
minimal 3D illustration, an empty translucent film strip curling softly in
mid-air, edges glowing pink-to-cyan gradient, a few detached glowing frames
floating away, soft cyan glow pool beneath, deep transparent background,
clean studio lighting, no text, no character, centered, negative space on top
```

### C3 `empty-tasks.png` — 任务队列为空

```
minimal 3D illustration, three hollow glowing rings orbiting a small suspended
diamond, one ring broken with digital glitch fragments drifting off, pink and
cyan gradient light, soft glow pool beneath, deep transparent background,
clean studio lighting, no text, no character, centered, negative space on top
```

### C4 `empty-search.png` — 搜索无结果

```
minimal 3D illustration, a magnifying glass made of glass and thin golden
frame, lens reflecting a faint pink four-pointed star, tiny particle dust
scattering inside the lens, soft glow pool beneath, deep transparent background,
clean studio lighting, no text, no character, centered, negative space on top
```

### C5 `empty-agent.png` — 智能成片未开始

```
minimal 3D illustration, a small floating clapperboard dissolving into glowing
pixels on its right half, pink-to-cyan pixel trail, a thin golden storyboard
frame outline hovering behind, soft glow pool beneath, deep transparent
background, clean studio lighting, no text, no character, centered,
negative space on top
```

### C6 `empty-error.png` — 加载失败

```
minimal 3D illustration, a cracked translucent hexagonal prism, cracks glowing
soft red-pink, a few shards suspended in air, faint glitch scan lines passing
through, dim glow beneath, deep transparent background, clean studio lighting,
no text, no character, centered, negative space on top
```

### D1 · 噪点 `noise.png`（全站叠加，别小看它）

```
seamless tileable monochrome film grain texture, uniform fine noise, pure black
background with subtle white speckles, no pattern, no gradient, no vignette,
512x512 seamless repeat
```

用途：铺在整页最上层，透明度 2.5%。这一层能把所有纯 CSS 色块从"网页感"救成"游戏 UI 感"。

### D2 · 扫描线 `scanline.png`（可选）

```
seamless tileable horizontal scanline texture, one thin bright line every 4
pixels on pure black, extremely subtle, 512x512 seamless repeat
```

### E1 / E2 · 素材卡占位图

```
abstract dark thumbnail background, #12162A base with a faint pink-cyan gradient
bloom in one corner, thin cyan corner brackets at 4 corners, small centered
four-pointed star watermark at 5% opacity, no text, minimal, 16:9
```

竖版（E2）同一条，把 `16:9` 换成 `9:16 vertical`。

### 可选：一段"故障"序列帧（P2，做页面切换动效）

如果要更"电子幽灵"，可以再出 4 张 512×512 的故障序列帧（同样的抽象星环，水平位移逐帧递增）。这个不做也能上线，纯锦上添花。

---

## 4. 统一负面词（每条都加上）

```
text, watermark, logo text, signature, human face close-up, realistic photo,
photograph, oversaturated, neon overload, clutter, busy background,
multiple characters, anime screencap, heavy outlines, cel shading,
jpeg artifacts, low quality, deformed hands, extra limbs
```

---

## 5. 不使用 AI 生成的（重要）

这几样必须用矢量/字体，AI 出了也没法用：

| 项 | 原因 | 怎么做 |
|---|---|---|
| 导航图标（20+ 个） | 需要统一笔画宽度、对齐像素网格 | 用现成图标库（Lucide / Tabler）改描边色即可 |
| 卡片四角 HUD 装饰 | 需要精确 12px 直角，AI 出的永远歪 | CSS `clip-path` 生成，或我写 SVG |
| 科技网格背景 | 需要严格 54px 周期 | CSS `repeating-linear-gradient` |
| 字体 | AI 出不了可用字库 | 见下 |

---

## 6. 字体（这块比图重要）

鸣潮用的是定制字体（字重窄、字面小、有机械感），拿不到。**别去网上找"鸣潮字体"**，多数是盗用或残缺。用这几个免费商用替代：

| 用途 | 推荐 | 说明 |
|---|---|---|
| 标题 / 大数字 | **HarmonyOS Sans SC** Bold | 窄字面，接近鸣潮标题调性 |
| 正文 | **HarmonyOS Sans SC** Regular | 与标题同族，省一次加载 |
| 数字 / 英文 | **Rajdhani** 或 **Saira Condensed** | 窄体科技感，用于时长、大小、编号 |

需要你提供 3 个 WOFF2 文件（或我从开源仓库下载后转换，你确认授权即可）：

```
fonts/HarmonyOS_Sans_SC_Bold.woff2
fonts/HarmonyOS_Sans_SC_Regular.woff2
fonts/Rajdhani-SemiBold.woff2
```

---

## 7. 交付方式

建一个文件夹，按这个结构放：

```
ui-kit/
├── logo-mark.png
├── favicon.svg
├── app-icon.png
├── hero-aemeath.png
├── hero-bg.jpg
├── sidebar-bg.jpg
├── empty-library.png
├── empty-records.png
├── empty-tasks.png
├── empty-search.png
├── empty-agent.png
├── empty-error.png
├── noise.png
├── cover-placeholder.jpg
├── cover-placeholder-v.jpg
└── fonts/
    ├── HarmonyOS_Sans_SC_Bold.woff2
    ├── HarmonyOS_Sans_SC_Regular.woff2
    └── Rajdhani-SemiBold.woff2
```

**命名必须一致**，我会按文件名直接对位，不用逐个问。

格式要求：
- 透明图必须是**真透明**（RGBA，alpha 通道有效），不要用黑色底冒充
- 不要带任何文字、水印、签名
- JPG 质量 ≥ 90，单张 ≤ 800KB（打包体积敏感）

---

## 8. 拿到之后我会做什么

1. 把色板写进 `frontend/src/styles/theme.css`（替换现有橙色系令牌，改动全部集中在变量层，组件不用动）
2. 新建 `frontend/src/assets/` 放图，`AppLayout` 接 logo 与侧边栏背景，`EmptyState` 接插画
3. `noise.png` 挂到 `App.vue` 顶层伪元素，全站生效
4. 字体用 `@font-face` + `font-display: swap` 注入，标题/数字分别接管
5. 顺手把 `tools/make_icon.py` 换成你的 `app-icon.png`，重新打包 exe

**如果你只想先看效果**：只给 A1 + B1 + B2 + D1 这 4 张，我就能先出一版能看的深色皮肤给你验收，其余的空态插画可以后续补。

---

## 9. 三个容易踩的坑（提前说）

1. **别把透明图做成黑底图**。深色主题下看着没问题，一旦切浅色主题就会出现一块黑方块。
2. **主视觉不要超过 2400px 宽**。再大对 UI 没意义，只会让首屏加载卡顿。
3. **空态插画别画太满**。它永远出现在"没有内容"的地方，画面本身也要"空"，否则用户会更焦虑。
