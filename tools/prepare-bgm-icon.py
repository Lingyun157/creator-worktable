"""把 素材/bgm-aemeath-icon.png 处理成背景音乐播放器用的 WebP 图标。

源图是 256x256 的 Q 版像素角色，上方有约 48px 全透明留白，两侧是一对
深蓝紫色翼状装饰。处理要点：

1. 按 alpha 裁掉四周透明留白，只留 4px 保住边缘柔光；
2. 用 LANCZOS 缩到 192px 宽（收起态只显示 36px，面板里 42px，
   192px 源足够覆盖高 DPI 屏，又比 256px 原图省一半体积）；
3. WebP 保留透明通道。像素风的小图最忌讳 JPEG 那种把透明边染成白底，
   浅色顶栏上会露出一块方形补丁。

输出被 MusicPlayer.vue 的收起态按钮与展开面板共用。可重复执行，输出覆盖。
只依赖 Pillow。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "素材" / "bgm-aemeath-icon.png"
OUT = ROOT / "frontend" / "public" / "art" / "bgm-aemeath.webp"

TARGET_W = 192
PAD = 4
QUALITY = 92


def trim_alpha(im: Image.Image, pad: int = PAD) -> Image.Image:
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


def main() -> None:
    if not SRC.exists():
        raise SystemExit(f"源图不存在：{SRC}")
    im = trim_alpha(Image.open(SRC))
    w, h = im.size
    if w > TARGET_W:
        im = im.resize((TARGET_W, round(h * TARGET_W / w)), Image.LANCZOS)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    im.save(OUT, "WEBP", quality=QUALITY, method=6, exact=True)
    print(f"{SRC.name} {w}x{h} -> {OUT.name} {im.width}x{im.height} "
          f"{OUT.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
