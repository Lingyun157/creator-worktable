"""把 素材/ 下 16 张 UI 组件素材整理成前端可直接用的 WebP。

这批素材和之前的「四张大图」不同：全是组件级小图（导航态、按钮、面板框、
分隔线、角标…），且大部分**内部是镂空的**——只有粉青双色描边、切角和晶体
装饰。因此处理重点是：

1. 按 alpha 裁掉多余透明留白，但保留 6px 外发光，避免把柔光切掉；
2. 转 WebP 保留透明通道，16 张 PNG 合计约 500KB → WebP 约 150KB；
3. ``13_corner_brackets`` 拆成四张单角图。整张铺满容器会随长宽比把四角
   拉变形，拆开后用固定尺寸贴在四个角上，角标永远保持原比例。

只依赖 Pillow。可重复执行，输出会覆盖。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "素材"
OUT = ROOT / "frontend" / "public" / "art" / "ui"

QUALITY = 90
PAD = 6

#: 源文件名（不含扩展名） -> 输出名（不含 ui- 前缀 / .webp）
ASSETS: dict[str, str] = {
    "01_nav_active_pink": "nav-active",
    "02_nav_idle_ice": "nav-idle",
    "03_button_primary": "btn-primary",
    "04_button_secondary": "btn-secondary",
    "05_avatar_frame_square": "avatar-square",
    "06_avatar_frame_round": "avatar-round",
    "07_title_chip_frame": "title-chip",
    "08_content_panel_frame": "panel-frame",
    "09_compact_card_frame": "card-frame",
    "10_divider_horizontal": "divider-h",
    "11_divider_vertical": "divider-v",
    "12_scrollbar_thumb": "scrollbar-thumb",
    "14_crystal_sparkles": "sparkles",
    "15_toggle_orb": "toggle-orb",
    "16_nav_pill_long": "pill-long",
}

CORNERS = ("tl", "tr", "bl", "br")


def trim_alpha(im: Image.Image, pad: int = PAD) -> Image.Image:
    """按 alpha 裁掉四周全透明边距，四周各留 pad 像素保住外发光。"""
    im = im.convert("RGBA")
    bbox = im.getchannel("A").getbbox()
    if not bbox:
        return im
    left, top, right, bottom = bbox
    return im.crop(
        (
            max(0, left - pad),
            max(0, top - pad),
            min(im.width, right + pad),
            min(im.height, bottom + pad),
        )
    )


def corner_piece(im: Image.Image, quadrant: str) -> Image.Image:
    """从四角括号整图里切出一个角。

    只裁掉**内侧**的透明边，贴着容器外沿的那两边原样保留。这样把单角图用
    ``background-position: left top`` 贴到容器角上时，角标与容器边的间距和
    设计稿完全一致；若四周都 trim，角标会整个贴死在边上。
    """
    im = im.convert("RGBA")
    w, h = im.size
    hw, hh = w // 2, h // 2
    boxes = {
        "tl": (0, 0, hw, hh),
        "tr": (hw, 0, w, hh),
        "bl": (0, hh, hw, h),
        "br": (hw, hh, w, h),
    }
    part = im.crop(boxes[quadrant])
    bbox = part.getchannel("A").getbbox()
    if not bbox:
        return part
    left, top, right, bottom = bbox
    # 外侧边不裁：tl 保留 left/top，tr 保留 right/top，以此类推
    if quadrant in ("tl", "bl"):
        left = 0
    else:
        right = part.width
    if quadrant in ("tl", "tr"):
        top = 0
    else:
        bottom = part.height
    return part.crop((left, top, right, bottom))


def save(im: Image.Image, name: str) -> tuple[str, tuple[int, int], int]:
    path = OUT / f"ui-{name}.webp"
    im.save(path, "WEBP", quality=QUALITY, method=6)
    return path.name, im.size, path.stat().st_size


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    rows: list[tuple[str, tuple[int, int], int]] = []

    for src_name, out_name in ASSETS.items():
        src = SRC / f"{src_name}.png"
        if not src.exists():
            raise FileNotFoundError(src)
        with Image.open(src) as raw:
            im = trim_alpha(raw.convert("RGBA"))
        rows.append(save(im, out_name))

    src = SRC / "13_corner_brackets.png"
    with Image.open(src) as raw:
        whole = trim_alpha(raw.convert("RGBA"), pad=2)
    for quadrant in CORNERS:
        rows.append(save(corner_piece(whole, quadrant), f"corner-{quadrant}"))

    total = sum(r[2] for r in rows)
    print(f"输出目录：{OUT}")
    print(f"{'文件':<36} {'尺寸':<12} {'体积':>9}")
    for name, size, nbytes in rows:
        print(f"{name:<36} {f'{size[0]}x{size[1]}':<12} {nbytes / 1024:>7.1f}K")
    print(f"共 {len(rows)} 张，合计 {total / 1024:.1f} KB")


if __name__ == "__main__":
    main()
