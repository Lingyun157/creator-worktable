"""把用户提供的两张爱弥斯背景组件转成 WebP 放进前端静态资源。

源图（用户自制，保留在 Pictures 不动）：
  aemeath_global_bg_1600x1000.png   1600x1000 RGBA，alpha 上限 57，中心留白
  aemeath_sidebar_bg_248x1024.png   248x1024  RGBA，中段留白，上下有装饰

两张图都靠极低 alpha 的淡彩线条成像（全局图 alpha 上限仅 57）。
实测 WebP 有损编码的 alpha 通道是独立无损的（q75/q90/q95 的 alpha 平均绝对差
都是 0，可见形状完全保留），而 q90 比无损编码省一半体积、颜色偏差又明显小于
q75，所以统一取 quality=90 / method=6：全局图 1060KB → 436KB，
侧栏图 178KB → 80KB。

用法：python tools/prepare-bg-assets.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SOURCE_DIR = Path(r"C:\Users\20800\Pictures")
OUT_DIR = ROOT / "frontend" / "public" / "art"

# (源文件名, 输出文件名, 期望尺寸)
JOBS: tuple[tuple[str, str, tuple[int, int]], ...] = (
    ("aemeath_global_bg_1600x1000.png", "global-bg.webp", (1600, 1000)),
    ("aemeath_sidebar_bg_248x1024.png", "sidebar-bg.webp", (248, 1024)),
)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for src_name, out_name, expected in JOBS:
        src = SOURCE_DIR / src_name
        if not src.exists():
            raise FileNotFoundError(f"缺少源图：{src}")
        with Image.open(src) as im:
            rgba = im.convert("RGBA")
            if rgba.size != expected:
                raise ValueError(f"{src_name} 尺寸 {rgba.size} 与规格 {expected} 不符")
            out = OUT_DIR / out_name
            rgba.save(out, "WEBP", quality=90, method=6)
        print(
            f"{src_name} -> {out_name}  {expected[0]}x{expected[1]}  "
            f"{src.stat().st_size // 1024}KB -> {out.stat().st_size // 1024}KB"
        )


if __name__ == "__main__":
    main()
