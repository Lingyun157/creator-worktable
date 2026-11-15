"""把整站壁纸转码成 WebP，供皮肤 CSS 作为跨视口背景使用。

源图：素材/aemeath-app-bg.jpg（1672x941，粉发角色在右、淡紫天空与白花）
输出：frontend/public/art/app-bg.webp

只做编码转换，不裁边、不改色 —— 这张是满屏底图，`background-size: cover`
由浏览器按视口裁切，源文件必须保留完整构图。深浅色不再派生第二张图，
统一由 CSS 的半透明 veil 压暗，避免两张图在侧栏边缘出现接缝。
"""

from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / '素材' / 'aemeath-app-bg.jpg'
DST = ROOT / 'frontend' / 'public' / 'art' / 'app-bg.webp'


def main() -> None:
    im = Image.open(SRC).convert('RGB')
    DST.parent.mkdir(parents=True, exist_ok=True)
    im.save(DST, 'WEBP', quality=88, method=6)
    print(f'{SRC.name} {im.size} {SRC.stat().st_size / 1024:.0f}KB')
    print(f'-> {DST.relative_to(ROOT)} {DST.stat().st_size / 1024:.0f}KB')


if __name__ == '__main__':
    main()
