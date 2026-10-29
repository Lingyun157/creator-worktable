# 背景音乐播放器 · 素材规格书

> 这份文档对应 **已经做好的** 播放器，不是提案。
> 播放器本身 95% 由 CSS 绘制（唱片、进度环、金角线、音量条全是代码），
> 所以真正需要出图的只有 **2 张**，其余给了「不必出图」的理由，避免白做。

---

## 0. 播放器现在长什么样

| 项 | 值 |
|---|---|
| 位置 | 顶栏最右侧，`GlobalTaskIndicator` 右边 |
| 收起态尺寸 | **34 × 34 px** 圆形（不占布局，只占一个按钮位） |
| 展开态尺寸 | **272 px** 宽浮层，右对齐，盖在内容之上而非挤压布局 |
| 唱片本体 | 26 px 圆形，同心沟槽 + 中心 14 px 标签 + 耳机图标 |
| 进度环 | 播放时才亮，1.5 px 描边，从 12 点方向顺时针 |
| 动效 | 唱片 5.5 s 匀速旋转；面板 200 ms 淡入 + 6 px 上浮 |

**设计意图**：它必须"看不见"。收起时只是顶栏右侧一枚小圆片，和「0 活跃任务」并排；
只有用户主动点开，才浮出歌单。所以所有素材都只能是**小而精的图形**，任何描边超过 1 px 的插画都会把它撑成一个视觉块。

---

## 1. 设计令牌（出图请严格按这些色值）

### 深色（默认主场景）

| 用途 | 色值 |
|---|---|
| 爱弥斯粉 | `#FF8FC4` |
| 飘带紫 | `#B98CFF` |
| 电子青 | `#6FE7FF` |
| 金线 | `#E7C98F` |
| 面板底色 | `#0D101B` |
| 面板更深一档 | `#090B13` |
| 中心孔（唱片标签底） | `#120E19` |
| 主文字 | `#F4EEF8` |
| 次文字 | `rgba(228,216,236,.5)` |

### 浅色（白瓷）

| 用途 | 色值 |
|---|---|
| 主色 | `#D6448A` |
| 紫 | `#8B5CF6` |
| 青 | `#0EA5B7` |
| 金线 | `#B8873F` |
| 面板 | `#FFFFFF` |
| 主文字 | `#2A2030` |

> 品牌渐变：`linear-gradient(122deg, #FF8FC4 0%, #C98BFF 100%)`
> **出图硬约束**：只出深色版。浅色由代码派生（沿用 `tools/make-light-frame.py` 的「保留色相反转明度」，不要用纯 RGB 反相——那会把粉翻绿、青翻橙）。

---

## 2. 素材清单

| # | 文件 | 优先级 | 尺寸 | 用途 |
|---|---|---|---|---|
| A | `disc-label.png` | **必需** | 512 × 512 | 替换唱片中心的耳机图标 |
| B | `empty-list.webp` | **必需** | 480 × 300 | 歌单为空时的插画 |
| C | `noise-tile.png` | 可选 | 512 × 512 | 面板噪点纹理（可平铺） |
| D | 波形图 | **不要出** | — | 波形随歌曲变化，必须由代码算 |

### 不需要出图的（重要，省工）

- **播放 / 暂停 / 上一首 / 下一首 / 循环 / 音量**：全部用 Element Plus 图标 + 文字标识（`ALL` / `1` / `VOL`），矢量在 12–16 px 下比任何位图都干净。
- **进度环**：`conic-gradient` + `mask` 实现，实时跟随播放进度，图做不到。
- **四角金线**：8 段 `linear-gradient` 拼的 1 px 线，缩放不失真。
- **唱片沟槽**：`repeating-radial-gradient`，比贴图更锐利。

---

## 3. 提示词

### A. 唱片中心标签 `disc-label.png`

显示尺寸只有 **14 px**，所以细节必须砍到"远看是一个点，近看是一个符号"。
建议画成一张**圆形唱片标签**（像黑胶中间那圈纸标），而不是图标——图标在 14 px 会糊成一团。

```
A circular vinyl record center label, perfectly round, isolated on fully
transparent background, 512x512. Deep near-black base #120E19 with a very
subtle warm vignette. A thin 1px ring in pearl white at 92% radius. Inside it,
a ring of 24 tiny radial tick marks in muted gold #E7C98F, evenly spaced,
only 2px tall. At the exact center, a minimal abstract emblem: two
interlocking arcs forming an infinity-like loop, rendered as a single 3px
pearl-pink stroke #FFD7EA, soft outer glow, nothing else. A faint
pink-to-cyan gradient wash (#FF8FC4 -> #6FE7FF) bleeding in from the lower
left edge at 15% opacity. Flat vector style, crisp edges, no perspective,
no drop shadow outside the circle, no text, no letters.
```

中文要点：纯圆形、透明底、深底 `#120E19`、外圈 1px 珍珠白、24 根 2px 金色刻度、中心一枚 3px 粉白双弧循环符号、左下角极淡粉青渐变、**无文字**、无外投影。

> 为什么不要文字：14 px 下的字母一定是噪点。要品牌感就用符号，不用字。

### B. 空态插画 `empty-list.webp`

出现在"歌单为空"时，只有 **约 200 px 宽**，是面板里唯一一块有插画的区域。
要求是"线描 + 光"，不是"场景图"。

```
A minimal line-art illustration of floating headphones, isolated on fully
transparent background, 480x300, horizontal composition. Single-weight 2px
strokes in pearl white #FFD7EA, no fill except a soft inner glow. The
headphones float at the left third, tilted 12 degrees, softly glowing at the
earcups in pink #FF8FC4. To their right, three small eighth-note glyphs drift
upward with increasing transparency, connected by a thin dotted curve in
electronic cyan #6FE7FF. Behind everything, a very faint horizontal light
band fades out at both ends, pink on the left transitioning to cyan on the
right at 12% opacity. Lots of empty space, 70% of the canvas is transparent.
Flat vector, thin uniform line weight, no shading, no gradients inside
shapes, no text, no frame, no background.
```

中文要点：2px 等宽线、珍珠白、耳机偏左倾斜 12°、耳罩粉光、右侧三个渐隐音符用青色虚线串起、背景一条粉→青的极淡横向光带（12%）、**画面 70% 留空**、无文字无边框。

> 留空是硬要求：它要能塞进 272 px 的面板而不显得挤。

### C. 噪点纹理 `noise-tile.png`（可选）

只在你想让面板更有"电子幽灵"质感时才需要。现在面板靠 `backdrop-filter` 已经够。

```
A seamless tileable monochrome noise texture, 512x512, pure grayscale.
Fine 1px film grain, gaussian distribution, no visible pattern or seams,
no large blobs or scratches. Mid-gray around #808080 with +-12 levels of
variation. Flat, no vignette, no color.
```

用法：`opacity: .035`、`mix-blend-mode: overlay` 叠在面板上。**超过 5% 就会显脏**。

### D. 播放波形 —— 不要出图

波形要跟着歌曲实时变化，静态图无法表达。已用 CSS 伪元素 + `animation-delay` 做过一版，
但 26 px 圆片里塞波形会糊，最终砍掉，改为**进度环**承担这个信息。

如果你真的想要"跳动的音柱"，正确做法是 `AnalyserNode` + `<canvas>`，不是贴图。需要的话我另做。

---

## 4. 通用负面词（每张都加上）

```
text, letters, watermark, logo, signature, frame, border, background,
perspective, 3d render, photorealistic, heavy shadow, thick outlines,
blurry, jpeg artifacts, busy details, multiple objects, cluttered
```

---

## 5. 交付规范

| 项 | 要求 |
|---|---|
| 格式 | A 用 PNG（要锐利边缘）；B 用 WEBP（渐变多） |
| 透明 | 必须是**真透明**（alpha=0），不要用白底/黑底冒充 |
| 体积 | 单张 < 120 KB。导出后跑 `tools/prepare-skin-assets.py` 里同款压缩参数 |
| 边距 | A 的圆要贴满画布（不留白边），B 四周留 8% 安全边 |
| 分辨率 | 按上表 1:1 出，不要放大后交付 |

---

## 6. 接入方式（我拿到图后改哪里）

1. 把文件放进 `frontend/public/art/music/`（该目录需新建）。
2. **A 唱片标签**：改 `frontend/src/components/MusicPlayer.css` 的 `.bgm__disc::after`
   ```css
   .bgm__disc::after {
     inset: 4px;                      /* 6px -> 4px，给图片让出空间 */
     background: url('/art/music/disc-label.png') center / 100% 100% no-repeat;
     box-shadow: none;
   }
   ```
   同时把 `.bgm__glyph` 那枚耳机图标删掉（图里已经有符号了）。

3. **B 空态插画**：改 `MusicPlayer.vue` 的 `.bgm__empty`，插一句
   ```html
   <img class="bgm__empty-art" src="/art/music/empty-list.webp" alt="" />
   ```
   并在 CSS 里给 `.bgm__empty-art { width: 100%; max-width: 200px; margin: 0 auto 6px; display: block; }`。

4. **浅色版派生**：把 `tools/make-light-frame.py` 的 `invert_lightness()` 复用到这两张图上，
   生成 `disc-label-light.png` / `empty-list-light.webp`，再用 `html:not(.dark)` 覆盖 `background-image`。

---

## 7. 一句话总结给"出图的人"

> 只要两张：一张 **14 px 的唱片标签**（圆、深底、金刻度、中心一个循环符号、无字），
> 一张 **200 px 的空态线描**（耳机 + 音符 + 极淡光带、70% 留空、2px 线）。
> 都是透明底的极简线稿风，颜色只用 `#FFD7EA` / `#FF8FC4` / `#6FE7FF` / `#E7C98F`。
> 任何"丰富"都是错的。
