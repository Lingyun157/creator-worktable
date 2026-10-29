"""把 素材/ 下的原图整理成前端可直接用的皮肤资源。

做四件事，都是为了让图在界面里「不脏、不卡、不糊」：
1. 裁掉透明边距 —— 原图留白很大，直接铺会白白浪费带宽，定位也不好算
2. 转 WebP 并限制宽度 —— 原 PNG 合计 7.1MB，进 CSS 背景会明显拖慢首屏
3. 品牌头像是白底，抠成透明后才能在深色侧边栏上不显得像一块白膏药
4. 顺带产出 favicon

只依赖 Pillow，不引入 numpy（构建机没装，也不该为一次性的图处理去装）。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "素材"
OUT = ROOT / "frontend" / "public" / "art"
PREVIEW = Path("D:/tmp/skin_check.png")

QUALITY_ART = 88
QUALITY_THUMB = 82


def trim_alpha(im: Image.Image, pad: int = 2) -> Image.Image:
    """按 alpha 通道裁掉四周全透明的边距。"""
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    bbox = im.split()[3].getbbox()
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


def crop_to_frame(im: Image.Image, pad: int = 3, thresh: int = 140) -> Image.Image:
    """裁到 HUD 框线的外接框，把框外那圈外发光去掉。

    为什么必须裁：面板图在框线之外还画了一圈粉色/青色的外发光（左 29px、上
    26px、右 23px、下 24px）。CSS 里这张图是 `background-size: 100% 100%`
    铺满伪元素的，于是那圈光正好落在框线**外侧**，看起来就像图片溢出了面板
    边界 —— 底部那条尤其明显，直接压到统计带的边上。

    只按 alpha 裁（trim_alpha）不够：外发光不是透明的，会被当成有效内容留下。
    这里改用「亮度 + 不透明度」找真正可见的线，线以外的一律不要。
    """
    if im.mode != "RGBA":
        im = im.convert("RGBA")
    px = im.load()
    w, h = im.size
    xs: list[int] = []
    ys: list[int] = []
    # 隔行隔列取样：1600x682 逐像素跑一遍没有必要，线宽远超取样步长
    for y in range(0, h, 2):
        for x in range(0, w, 2):
            r, g, b, a = px[x, y]
            if a > 60 and (r * 299 + g * 587 + b * 114) // 1000 >= thresh:
                xs.append(x)
                ys.append(y)
    if not xs:
        return im
    return im.crop(
        (
            max(0, min(xs) - pad),
            max(0, min(ys) - pad),
            min(w, max(xs) + pad),
            min(h, max(ys) + pad),
        )
    )


def fade_bottom(im: Image.Image, start: float = 0.76) -> Image.Image:
    """把底边做成透明渐隐，让图能「长」进深色背景里。

    为什么不交给 CSS mask：无头 Chrome 下伪元素的 mask-image 实测没生效，
    图会在容器边界处出现一条硬切线。直接烧进 alpha 通道就没有浏览器差异了。
    """
    im = im.convert("RGBA")
    w, h = im.size
    alpha = im.getchannel("A")
    ramp = Image.new("L", (1, h))
    y0 = max(1, int(h * start))
    for y in range(h):
        if y < y0:
            v = 255
        else:
            t = (y - y0) / max(1, h - y0)
            v = int(255 * max(0.0, 1.0 - t * t))
        ramp.putpixel((0, y), v)
    ramp = ramp.resize((w, h), Image.BILINEAR)
    im.putalpha(Image.composite(alpha, Image.new("L", (w, h), 0), ramp))
    return im


def save_webp(im: Image.Image, name: str, max_width: int, quality: int = QUALITY_ART) -> Path:
    if im.width > max_width:
        ratio = max_width / im.width
        im = im.resize((max_width, round(im.height * ratio)), Image.LANCZOS)
    dst = OUT / name
    im.save(dst, "WEBP", quality=quality, method=6)
    return dst


def knockout_white_bg(im: Image.Image, thresh: int = 30) -> Image.Image:
    """把与四边连通的浅色背景变透明。

    只删「和边缘连通」的浅色，所以角色内部的白色衣物会被黑色描边保护住。
    像素画背景是白到浅灰的渐变，单个种子点填不满，因此沿四边密集布种。
    """
    work = im.convert("RGBA")
    # 先降到 512 处理：flood fill 是纯 Python 实现，按原图尺寸跑会很慢
    scale = 512 / max(work.size)
    size = (max(1, round(work.width * scale)), max(1, round(work.height * scale)))
    rgb = work.resize(size, Image.LANCZOS).convert("RGB")
    w, h = rgb.size

    marker = (255, 0, 255)
    seeds: list[tuple[int, int]] = []
    step = 8
    for x in range(0, w, step):
        seeds += [(x, 0), (x, h - 1)]
    for y in range(0, h, step):
        seeds += [(0, y), (w - 1, y)]
    for seed in seeds:
        if rgb.getpixel(seed) == marker:
            continue
        ImageDraw.floodfill(rgb, seed, marker, thresh=thresh)

    # magenta 命中的就是背景，做成遮罩
    mask = Image.new("L", (w, h), 255)
    px_mask, px_rgb = mask.load(), rgb.load()
    for y in range(h):
        for x in range(w):
            if px_rgb[x, y] == marker:
                px_mask[x, y] = 0

    # 轻微收缩再羽化：抠图边缘常留一圈浅色毛边，放在深底上像发光的脏边
    mask = mask.filter(ImageFilter.MinFilter(3))
    mask = mask.filter(ImageFilter.GaussianBlur(0.6))

    cut = rgb.convert("RGBA")
    cut.putalpha(mask)
    return cut.resize(work.size, Image.LANCZOS)


def build_favicon(mark: Image.Image) -> None:
    dst = ROOT / "frontend" / "public"
    mark.resize((180, 180), Image.LANCZOS).save(dst / "apple-touch-icon.png")
    mark.resize((32, 32), Image.LANCZOS).save(dst / "favicon-32.png")
    mark.save(dst / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48)])


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    report: list[str] = []

    # ---------- 1. 立绘：裁边 + 限宽 + 底边渐隐 ----------
    hero = fade_bottom(trim_alpha(Image.open(SRC / "hero-aemeath.png")), start=0.74)
    p = save_webp(hero, "hero-character.webp", max_width=1280)
    report.append(f"{p.name:22s} {hero.width}x{hero.height} -> {p.stat().st_size / 1024:6.0f} KB")

    # ---------- 2. 四角光带 ----------
    rays = fade_bottom(trim_alpha(Image.open(SRC / "hero-bg.png"), pad=0), start=0.55)
    p = save_webp(rays, "hero-rays.webp", max_width=1400, quality=QUALITY_THUMB)
    report.append(f"{p.name:22s} {rays.width}x{rays.height} -> {p.stat().st_size / 1024:6.0f} KB")

    # ---------- 3. HUD 面板框 ----------
    # 先按 alpha 去空白，再裁到框线外接框 —— 后者是为了切掉框外的外发光，
    # 否则它会越过框线漏到面板外面（详见 crop_to_frame 的注释）。
    panel = crop_to_frame(trim_alpha(Image.open(SRC / "sidebar-bg.png"), pad=0))
    p = save_webp(panel, "panel-frame.webp", max_width=1600, quality=QUALITY_ART)
    report.append(f"{p.name:22s} {panel.width}x{panel.height} -> {p.stat().st_size / 1024:6.0f} KB")

    # ---------- 4. 品牌头像：抠白底 ----------
    cut = trim_alpha(knockout_white_bg(Image.open(SRC / "logo-mark.png")), pad=4)
    mark = cut.resize((256, 256), Image.LANCZOS)
    mark.save(OUT / "brand-mark.png")
    report.append(f"{'brand-mark.png':22s} 256x256 -> {(OUT / 'brand-mark.png').stat().st_size / 1024:6.0f} KB")

    build_favicon(mark)
    report.append("favicon.ico / favicon-32.png / apple-touch-icon.png 已生成")

    # ---------- 5. 深色底合成预览，供人眼验收 ----------
    check = Image.new("RGBA", (1000, 420), (10, 12, 20, 255))
    prev = Image.open(OUT / "hero-character.webp").convert("RGBA")
    prev.thumbnail((640, 400), Image.LANCZOS)
    check.alpha_composite(prev, (0, 20))
    check.alpha_composite(mark.resize((120, 120), Image.LANCZOS), (840, 40))
    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    check.convert("RGB").save(PREVIEW)

    total = sum(f.stat().st_size for f in OUT.iterdir() if f.is_file())
    print("\n".join(report))
    print(f"{'合计':22s} {total / 1024:.0f} KB  (原 PNG 7.1 MB)")


if __name__ == "__main__":
    main()
