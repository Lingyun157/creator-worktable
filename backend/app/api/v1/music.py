"""背景音乐歌单（BGM）。

设计取舍：

* **不建表、不缓存** —— 歌单就是磁盘目录的实时投影。用户往 ``音乐/`` 里丢文件、
  删文件，刷新页面即生效，不需要任何「导入」动作。
* **不引入 ID3 库** —— 只为读一个标题就多背一个 mutagen 依赖（打包体积 + 协议）
  不划算。改为识别文件名约定 ``艺术家 - 曲名``，认不出来的统一回落到文件名本身。
* **音频走静态挂载直出** —— Starlette 0.41 的 ``FileResponse`` 已支持 Range 请求，
  所以前端拖动进度条可用，不必自己写流式响应。
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Request

from app.core.paths import PROJECT_DIR
from app.core.response import ok

router = APIRouter(tags=["音乐"])

#: 与 constants.AUDIO_EXTS 对齐，但只保留浏览器原生能解码的格式。
#: wma / aiff 这类 Chromium 放不出来，列进去只会变成一条点了没反应的死条目。
PLAYABLE_SUFFIXES: set[str] = {
    ".mp3",
    ".m4a",
    ".aac",
    ".flac",
    ".wav",
    ".ogg",
    ".oga",
    ".opus",
    ".weba",
}

#: 歌单目录名（项目根 / exe 同级）。中文名是为了让用户一眼能找到。
MUSIC_DIR_NAME = "音乐"


def music_path() -> Path:
    """歌单目录的绝对路径，不存在时按需创建。

    ``StaticFiles`` 在 import 阶段就要求目录存在，否则直接抛 RuntimeError 把整个
    后端带崩（``/assets`` 挂载处踩过同一个坑），所以这里必须主动建目录。
    """
    p = PROJECT_DIR / MUSIC_DIR_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def _natural_key(text: str) -> list[object]:
    """把 ``2`` 排在 ``10`` 前面的排序键。"""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", text)]


def _split_name(stem: str) -> tuple[str, str]:
    """从文件名猜「艺术家 / 曲名」。

    支持三种常见写法，其余一律当作纯曲名：
    * ``艺术家 - 曲名``
    * ``01. 曲名`` / ``01 曲名``  → 去掉序号
    * ``曲名``
    """
    text = stem.strip()

    # 去掉开头的音轨号：01. / 01- / 01_
    text = re.sub(r"^\s*\d{1,3}\s*[.\-_、]\s*", "", text)

    for sep in (" - ", " – ", " — ", "-"):
        if sep in text:
            left, _, right = text.partition(sep)
            left, right = left.strip(), right.strip()
            if left and right:
                return right, left
    return text, "未知艺术家"


def _scan(directory: Path) -> list[dict]:
    """扫盘生成歌单。支持一层子目录（按专辑分文件夹），跳过隐藏文件。"""
    tracks: list[dict] = []
    for file in directory.rglob("*"):
        if not file.is_file() or file.name.startswith("."):
            continue
        if file.suffix.lower() not in PLAYABLE_SUFFIXES:
            continue
        rel = file.relative_to(directory).as_posix()
        title, artist = _split_name(file.stem)
        stat = file.stat()
        tracks.append(
            {
                "id": rel,
                "title": title,
                "artist": artist,
                # 相对路径直接拼到静态挂载上；浏览器会自己做 URL 编码
                "url": f"/music/{rel}",
                "album": rel.split("/")[0] if "/" in rel else "",
                "size": stat.st_size,
                "mtime": int(stat.st_mtime),
            }
        )

    # 专辑（子目录）优先，其次自然序文件名
    tracks.sort(key=lambda t: (_natural_key(t["album"]), _natural_key(t["id"])))
    return tracks


@router.get("/music/playlist", summary="背景音乐歌单（实时扫盘）")
def music_playlist(request: Request) -> dict:
    """返回 ``音乐/`` 目录下的可播放音频列表。

    每次请求都重新扫盘：目录通常只有几十个文件，开销远低于维护索引的一致性成本。
    """
    directory = music_path()
    tracks = _scan(directory)
    return ok(
        {
            "dir": str(directory),
            "count": len(tracks),
            "tracks": tracks,
        },
        request=request,
    )
