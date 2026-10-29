"""把深底 HUD 面板图转成浅色版本（保留色相，只反转明度）。

直接 RGB 反相会把色相一起翻掉：青→橙、粉→绿，整张图会变成旧羊皮纸，和品牌色
（粉/紫/青/金）对不上。所以这里走 HSL 通道，只把 **明度 L → 1-L** 翻过来：

- 深海军蓝底 (L≈0.07) → 淡蓝瓷白 (L≈0.92)，正好当浅色的面板底
- 白紫色线框 (L≈0.85) → 深紫灰 (L≈0.40)，在瓷底上清晰可读
- 金色刻线 (L≈0.75) → 更深的金 (L≈0.47)，金依然是金
- 左粉右青的外发光保留色相，变成浅浅的粉雾与青雾

反转后的明度会被压进 [0.30, 0.97]：低于 0.30 会糊成一团黑，高于 0.97 则在白底上
彻底消失。饱和度同时略微提一点，补偿反转后大面积低饱和造成的"发灰"。

输出只给浅色用。深色继续用原图 —— 浅色线在深底上反而看不见。
"""

from __future__ import annotations

import colorsys
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "frontend" / "public" / "art"
# 直接拿 prepare-skin-assets.py 已经裁好外发光圈的深色框做输入：
# 两个主题共用同一个外接框，框线位置才不会一深一浅对不上。
SRC = ART / "panel-frame.webp"
OUT = ART / "panel-frame-light.webp"
CHECK = ROOT / "docs" / "ui-skin-preview" / "_check-frame-light.png"

# 反转后的明度区间。下界太低会出黑斑，上界太高线就没了
L_MIN, L_MAX = 0.30, 0.97
SAT_BOOST = 1.25


def invert_lightness(im: Image.Image) -> Image.Image:
    """保留 H/S，把明度翻过来。"""
    out = im.copy()
    px = out.load()
    w, h = out.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            hue, lum, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            new_lum = L_MIN + (1.0 - lum) * (L_MAX - L_MIN)
            nr, ng, nb = colorsys.hls_to_rgb(hue, new_lum, min(1.0, sat * SAT_BOOST))
            px[x, y] = (int(nr * 255), int(ng * 255), int(nb * 255), a)
    return out


def build() -> Path:
    im = Image.open(SRC).convert("RGBA")

    # 已经是裁掉外发光圈的成品（约 1600x632），不用再缩：
    # 缩一半会让金角刻线糊掉，而这张图在前端正好铺到 1000~1600px 宽
    light = invert_lightness(im)
    # 轻微柔化，压掉逐像素反相放大出来的色带
    light = light.filter(ImageFilter.GaussianBlur(0.3))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    light.save(OUT, "WEBP", quality=88, method=6)

    # 白底验收图：只看线在白瓷上是否立得住
    CHECK.parent.mkdir(parents=True, exist_ok=True)
    check = Image.new("RGBA", light.size, (251, 248, 252, 255))
    check.alpha_composite(light)
    check.convert("RGB").resize((light.width // 2, light.height // 2), Image.LANCZOS).save(CHECK)
    return OUT


if __name__ == "__main__":
    path = build()
    print(f"{path.name}  {path.stat().st_size / 1024:.0f} KB")
