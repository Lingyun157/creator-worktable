"""从深色 hero-rays.webp 派生浅色版本，补浅色首屏中段的空白。

逻辑与 tools/make-light-frame.py 同源：保留 H/S，只把明度 L → 1-L。
纯 RGB 反相会把青翻橙、粉翻绿；HSL 反明度才能保持爱弥斯的粉紫青色相。

深色光带是近乎实底的暗色丝带，直接铺在浅色瓷白面板上会发灰、发脏；
派生后变成浅色实底 + 深一档的线条，在浅色面板上只留淡淡的丝带轮廓。

输出：frontend/public/art/hero-rays-light.webp（只给浅色用）
"""
from __future__ import annotations

import colorsys
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "frontend" / "public" / "art"
SRC = ART / "hero-rays.webp"
OUT = ART / "hero-rays-light.webp"

L_MIN, L_MAX = 0.30, 0.97
SAT_BOOST = 1.25


def invert_lightness(im: Image.Image) -> Image.Image:
    out = im.copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            hue, lum, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
            new_lum = L_MIN + (1.0 - lum) * (L_MAX - L_MIN)
            nr, ng, nb = colorsys.hls_to_rgb(hue, new_lum, min(1.0, sat * SAT_BOOST))
            px[x, y] = (int(nr * 255), int(ng * 255), int(nb * 255), a)
    return out


def main() -> None:
    im = Image.open(SRC).convert("RGBA")
    light = invert_lightness(im).filter(ImageFilter.GaussianBlur(0.3))
    light.save(OUT, "WEBP", quality=88, method=6)
    print(f"{SRC.name} {im.width}x{im.height} -> {OUT.name} {OUT.stat().st_size // 1024}KB")


if __name__ == "__main__":
    main()
