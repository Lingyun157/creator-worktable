"""生成桌面版应用图标（多尺寸 .ico）。

图标语义：紫色渐变圆角底 + 白色播放三角（视频创作），
右侧三道短杠暗示「分镜/轨道」。

用法：
    python tools/make_icon.py [输出路径]
默认输出 ``backend/packaging/worktable.ico``。
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
BG_TOP = (124, 92, 255)      # #7C5CFF
BG_BOTTOM = (76, 48, 214)    # #4C30D6
WHITE = (255, 255, 255, 255)


def _vertical_gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    grad = Image.new("RGB", (1, size))
    for y in range(size):
        t = y / max(size - 1, 1)
        grad.putpixel(
            (0, y),
            tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3)),
        )
    return grad.resize((size, size), Image.Resampling.BICUBIC)


def build_icon() -> Image.Image:
    # 4 倍超采样后缩小，边缘更干净
    scale = 4
    canvas = SIZE * scale

    mask = Image.new("L", (canvas, canvas), 0)
    ImageDraw.Draw(mask).rounded_rectangle(
        (0, 0, canvas - 1, canvas - 1),
        radius=int(canvas * 0.24),
        fill=255,
    )

    base = _vertical_gradient(canvas, BG_TOP, BG_BOTTOM).convert("RGBA")
    base.putalpha(mask)

    draw = ImageDraw.Draw(base)

    # 播放三角（略偏左，给右侧轨道留空间）
    tri_h = canvas * 0.40
    tri_w = tri_h * 0.86
    cx, cy = canvas * 0.42, canvas * 0.5
    draw.polygon(
        [
            (cx - tri_w * 0.34, cy - tri_h / 2),
            (cx - tri_w * 0.34, cy + tri_h / 2),
            (cx + tri_w * 0.66, cy),
        ],
        fill=WHITE,
    )

    # 右侧三道短杠（分镜轨道）
    bar_x = canvas * 0.735
    bar_w = canvas * 0.075
    for i, (y_off, h_off) in enumerate(((0.30, 0.10), (0.45, 0.14), (0.60, 0.10))):
        top = canvas * y_off
        draw.rounded_rectangle(
            (bar_x, top, bar_x + bar_w, top + canvas * h_off),
            radius=bar_w / 2,
            fill=(255, 255, 255, 255 if i == 1 else 210),
        )

    return base.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "backend" / "packaging" / "worktable.ico"
    out.parent.mkdir(parents=True, exist_ok=True)

    icon = build_icon()
    icon.save(
        out,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"icon written: {out}  ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
