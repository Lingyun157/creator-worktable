"""自定义皮肤素材（用户 DIY）。

与 BGM 歌单同一套思路：**磁盘目录就是素材库**。用户既可以自行往项目根的
``自定义皮肤/`` 里丢图（按槽位命名），也可以在设置页上传；后端实时扫盘，
前端按槽位把图覆盖到爱弥斯皮肤骨架对应的 CSS 变量 / 背景规则上。

之所以复用爱弥斯骨架而不是另写一套布局：那 858 行 CSS 已经处理好了异形导航、
九宫格边框、深浅色双版本、窄屏降级等一堆细节。DIY 只换「图 + 配色」就能
一比一替换，规格也直接对齐现有素材的真实像素尺寸（见 skins/slots.ts）。

安全约束：slot 必须命中白名单、扩展名限定图片、magic bytes 校验、单图 ≤12MB，
文件名由后端固定为 ``<slot><ext>``，不接受用户提供的路径。
"""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from PIL import Image

from app.core.errors import validation_error
from app.core.paths import PROJECT_DIR
from app.core.response import ok

router = APIRouter(tags=["皮肤"])

#: 素材目录名（项目根 / exe 同级）。中文名便于用户直接找到。
CUSTOM_SKIN_DIR_NAME = "自定义皮肤"

#: 槽位白名单：必须与 frontend/src/skins/slots.ts 的 SLOT_SPECS 完全一致
SLOT_IDS: tuple[str, ...] = (
    "global-bg",
    "sidebar-bg",
    "hero-character",
    "hero-rays",
    "panel-frame",
    "panel-frame-light",
    "nav-active",
    "nav-idle",
    "btn-primary",
    "btn-secondary",
    "title-chip",
    "card-frame",
    "brand-mark",
    "bgm-icon",
)

ALLOWED_SUFFIXES: dict[str, str] = {
    ".png": "image/png",
    ".webp": "image/webp",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

MAX_BYTES = 12 * 1024 * 1024

#: 目录里自动生成一份规格速查，用户不必打开设置页也能知道该做什么图。
#: 尺寸与 frontend/src/skins/slots.ts 保持一致（源文件是内置素材的真实像素值）。
SPEC_FILE_NAME = "素材规格.md"
SPEC_LINES: tuple[str, ...] = (
    "# 自定义皮肤素材规格",
    "",
    "把图片放进本目录，用下表的「文件名」命名即可；也可以在「设置 → 界面与更新」直接上传。",
    "未提供的槽位会自动沿用内置爱弥斯素材。支持 PNG / WebP / JPG，单张 ≤ 12MB。",
    "尺寸为建议值（与内置素材一致），不一致也能用，但可能被拉伸。",
    "",
    "| 文件名（任选一种扩展名） | 建议尺寸 | 用在哪儿 | 制图注意 |",
    "| --- | --- | --- | --- |",
    "| `global-bg.png` | 1600 × 1000 | 全站 fixed 背景底图 | 透明底、极低不透明度，中心留白，装饰靠右下与底边 |",
    "| `sidebar-bg.png` | 248 × 1024 | 左侧栏背景底图 | 透明底，中段留白给导航文字，装饰放上下两端 |",
    "| `hero-character.png` | 1280 × 655 | 首页首屏右侧立绘 | 透明底，主体靠右下，左上留空 |",
    "| `hero-rays.png` | 1400 × 700 | 首屏氛围光带 | 透明底，底边做渐隐 |",
    "| `panel-frame.png` | 1600 × 654 | 深色主题首屏外框 | 中心镂空，只画边框与四角 |",
    "| `panel-frame-light.png` | 1600 × 654 | 浅色主题首屏外框（可选） | 浅色版，缺省沿用深色版 |",
    "| `nav-active.png` | 296 × 86 | 侧栏选中项底图 | 两端斜切，文字区留白 |",
    "| `nav-idle.png` | 298 × 81 | 侧栏悬停底图 | 低亮度 |",
    "| `btn-primary.png` | 261 × 102 | 主按钮底图 | 亮面，中央够亮 |",
    "| `btn-secondary.png` | 268 × 86 | 次按钮底图 | 比主按钮更淡 |",
    "| `title-chip.png` | 295 × 140 | 顶栏标题胶囊 | 内部镂空 |",
    "| `card-frame.png` | 277 × 121 | 卡片描边框 | 内部镂空，只留描边 |",
    "| `brand-mark.png` | 256 × 256 | 侧栏品牌角标 / 站点图标 | 方形透明，小尺寸可辨 |",
    "| `bgm-icon.png` | 192 × 159 | 右上角音乐播放器图标 | 透明底，contain 居中 |",
    "",
    "另外可在设置页调整主色 / 渐变副色 / 点缀色（只改品牌色相，不改背景与文字）。",
    "",
)


def custom_skin_path() -> Path:
    """素材目录绝对路径，不存在时按需创建，并放一份规格速查。

    StaticFiles 在 import 阶段就要求目录存在，否则直接抛 RuntimeError 把后端带崩。
    """
    p = PROJECT_DIR / CUSTOM_SKIN_DIR_NAME
    p.mkdir(parents=True, exist_ok=True)
    spec = p / SPEC_FILE_NAME
    if not spec.exists():
        try:
            spec.write_text("\n".join(SPEC_LINES), encoding="utf-8")
        except OSError:
            pass  # 只读目录也不影响皮肤功能
    return p


def _asset_payload(directory: Path) -> dict[str, dict]:
    """按槽位扫盘；同一槽位只认扩展名合法的第一张图。"""
    assets: dict[str, dict] = {}
    for slot in SLOT_IDS:
        for file in sorted(directory.glob(f"{slot}.*")):
            if not file.is_file() or file.suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            stat = file.stat()
            assets[slot] = {
                "name": file.name,
                "url": f"/skin-assets/{file.name}?v={int(stat.st_mtime)}",
                "size": stat.st_size,
                "mtime": int(stat.st_mtime),
                "width": 0,
                "height": 0,
            }
            # 尺寸只用于设置页回显「实际上传尺寸」，读不到不影响使用
            try:
                with Image.open(file) as im:
                    assets[slot]["width"], assets[slot]["height"] = im.size
            except Exception:  # noqa: BLE001 - 损坏的图片交给浏览器自己报错
                pass
            break
    return assets


def _check_slot(slot: str) -> None:
    if slot not in SLOT_IDS:
        raise validation_error(f"未知的素材槽位：{slot}")


@router.get("/skin/assets", summary="自定义皮肤素材清单（实时扫盘）")
def skin_assets(request: Request) -> dict:
    directory = custom_skin_path()
    return ok({"dir": str(directory), "assets": _asset_payload(directory)}, request=request)


@router.post("/skin/upload", summary="上传一张自定义皮肤素材")
async def upload_skin_asset(
    request: Request,
    slot: str = Form(...),
    file: UploadFile = File(...),
) -> dict:
    """覆盖指定槽位；同名不同扩展名的旧文件会一起清掉，避免优先级歧义。"""
    _check_slot(slot)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise validation_error("仅支持 PNG / WebP / JPG 图片")

    data = await file.read(MAX_BYTES + 1)
    if not data:
        raise validation_error("文件内容为空")
    if len(data) > MAX_BYTES:
        raise validation_error("单张图片不能超过 12MB")

    # 扩展名可以被随便改，magic bytes 交给 Pillow 复核一次
    try:
        with Image.open(BytesIO(data)) as im:
            im.verify()
    except Exception as exc:  # noqa: BLE001
        raise validation_error("文件不是有效的图片") from exc

    directory = custom_skin_path()
    for old in directory.glob(f"{slot}.*"):
        if old.is_file() and old.suffix.lower() in ALLOWED_SUFFIXES:
            old.unlink()
    target = directory / f"{slot}{suffix}"
    target.write_bytes(data)

    return ok({"slot": slot, "assets": _asset_payload(directory), "dir": str(directory)}, request=request)


@router.delete("/skin/asset/{slot}", summary="删除指定槽位的自定义素材")
def delete_skin_asset(slot: str, request: Request) -> dict:
    _check_slot(slot)
    directory = custom_skin_path()
    removed = 0
    for old in directory.glob(f"{slot}.*"):
        if old.is_file() and old.suffix.lower() in ALLOWED_SUFFIXES:
            old.unlink()
            removed += 1
    return ok({"slot": slot, "removed": removed, "assets": _asset_payload(directory)}, request=request)
