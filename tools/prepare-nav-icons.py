"""把 图标/ 下的 6 张手绘插画整理成侧栏可用的方形透明图标。

原图比例差异很大（1128x413 横条 / 772x1234 竖条 / 256x256 小图），
直接铺进 24px 的图标位会被拉伸或大小不一，所以统一：
1. 按 alpha>24 裁掉四周纯透明边（顺带清掉插画自带的极淡柔光噪点）
2. contain 缩放进 192x192 方形透明画布，四周留内边距，不变形
3. 转 WebP，项目里其余皮肤素材也是这个格式

只依赖 Pillow。源图保留在用户 Pictures 目录，不做任何改动。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SRC = Path(r"C:\Users\20800\Pictures\图标")
OUT = Path(r"D:\创作工作台\frontend\public\art\ui")
PREVIEW = Path(r"D:\tmp\nav-icons-preview.png")

CANVAS = 192
PAD = 10
ALPHA_THRESHOLD = 24


def trim(im: Image.Image) -> Image.Image:
    """按 alpha 阈值裁边，阈值以下视为透明。"""
    im = im.convert("RGBA")
    a = im.getchannel("A").point(lambda v: 255 if v >= ALPHA_THRESHOLD else 0)
    bbox = a.getbbox()
    return im.crop(bbox) if bbox else im


def make_icon(path: Path) -> Image.Image:
    im = trim(Image.open(path))
    box = CANVAS - PAD * 2
    scale = min(box / im.width, box / im.height)
    size = (max(1, round(im.width * scale)), max(1, round(im.height * scale)))
    im = im.resize(size, Image.LANCZOS)
    canvas = Image.new("RGBA", (CANVAS, CANVAS), (0, 0, 0, 0))
    canvas.alpha_composite(im, ((CANVAS - size[0]) // 2, (CANVAS - size[1]) // 2))
    return canvas


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(SRC.glob("*.png"), key=lambda p: int(p.stem) if p.stem.isdigit() else 999)
    if not files:
        raise SystemExit(f"没有找到 PNG：{SRC}")

    icons: list[Image.Image] = []
    report: list[str] = []
    for i, p in enumerate(files, start=1):
        icon = make_icon(p)
        dst = OUT / f"nav-icon-{i}.webp"
        icon.save(dst, "WEBP", quality=88, method=6)
        src = Image.open(p)
        report.append(
            f"{p.name:8s} {src.width:5d}x{src.height:<5d} -> {dst.name:20s} "
            f"{CANVAS}x{CANVAS}  {dst.stat().st_size / 1024:5.1f} KB"
        )
        icons.append(icon)

    # 预览：左列原尺寸缩略、右列模拟 24px 实际显示（放大 6 倍便于目视）
    W, CELL = 760, 150
    prev = Image.new("RGB", (W, CELL * len(icons)), (246, 242, 250))
    draw = ImageDraw.Draw(prev)
    for i, icon in enumerate(icons):
        y = i * CELL
        big = Image.new("RGBA", (120, 120), (252, 249, 253, 255))
        big.alpha_composite(icon.resize((110, 110), Image.LANCZOS), (5, 5))
        prev.paste(big.convert("RGB"), (10, y + 15))
        small = icon.resize((24, 24), Image.LANCZOS).resize((144, 144), Image.NEAREST)
        for bgx, bg in enumerate(((255, 255, 255), (16, 19, 31))):
            cell = Image.new("RGBA", (144, 144), (*bg, 255))
            cell.alpha_composite(small)
            prev.paste(cell.convert("RGB"), (200 + bgx * 170, y + 3))
        draw.text((560, y + 55), f"nav-icon-{i+1}.webp", fill=(40, 25, 50))
        draw.text((560, y + 75), "24px x6 / 浅底 + 深底", fill=(90, 75, 100))
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    prev.save(PREVIEW)

    print("\n".join(report))
    print(f"\n预览 -> {PREVIEW}")


if __name__ == "__main__":
    main()
