"""统一二进制上传暂存服务。

借鉴 Frame Studio 的导入方式：前端用 XHR 把文件二进制流直接 POST 上来，
服务端边收边写到 D 盘暂存区，落盘后立刻用 ffprobe 探测元数据返回界面，
从而绕开「浏览器拿不到绝对路径」的限制。

暂存目录固定在 ``config.data_path / "uploads"``（项目位于 D 盘），
不会往系统盘写素材；暂存文件由导入任务完成或手动清理接口回收。
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import config
from app.core.constants import guess_media_type
from app.core.errors import AppError, ErrorCode
from app.services import media as media_service

logger = logging.getLogger(__name__)

#: 单文件上限，与前端上传进度条提示保持一致
MAX_UPLOAD_BYTES = 4 * 1024 * 1024 * 1024
_UPLOAD_ID_RE = re.compile(r"^[0-9a-f]{12}_[0-9A-Za-z._\-+ ()（）\u4e00-\u9fff]{1,120}$")


def _safe_name(name: str) -> str:
    """只保留文件名部分，去掉路径分隔符与控制字符。"""
    raw = str(name or "source").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = re.sub(r"[^\w.\-+ ()（）\u4e00-\u9fff]", "_", raw).strip()
    return (cleaned or "source")[:120]


def _create_no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def root() -> Path:
    p = config.data_path / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def new_target(name: str) -> tuple[str, Path]:
    """生成 upload_id 与落盘路径（尚未写入内容）。"""
    safe = _safe_name(name)
    upload_id = f"{uuid.uuid4().hex[:12]}_{safe}"
    return upload_id, root() / upload_id


def resolve(upload_id: str) -> Path:
    """把 upload_id 解析成暂存文件绝对路径，拒绝任何越界访问。"""
    if not _UPLOAD_ID_RE.fullmatch(upload_id or ""):
        raise AppError(ErrorCode.INVALID_PATH, "非法的上传文件标识")
    base = root().resolve()
    target = (base / upload_id).resolve()
    if not target.is_relative_to(base) or target.parent != base:
        raise AppError(ErrorCode.INVALID_PATH, "非法的上传文件标识")
    if not target.is_file():
        raise AppError(ErrorCode.INVALID_PATH, "上传文件已失效，请重新导入")
    return target


def delete(upload_id: str) -> bool:
    try:
        target = resolve(upload_id)
    except AppError:
        return False
    try:
        target.unlink()
        return True
    except OSError as exc:  # noqa: BLE001 - 清理失败不应影响主流程
        logger.warning("清理暂存文件失败 %s：%s", upload_id, exc)
        return False


def list_uploads() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for fp in root().glob("*"):
        if not fp.is_file():
            continue
        stat = fp.stat()
        name = fp.name.split("_", 1)[-1]
        out.append({
            "upload_id": fp.name,
            "name": name,
            "size": stat.st_size,
            "media_type": guess_media_type(fp.suffix.lower()),
            "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
        })
    return sorted(out, key=lambda x: x["created_at"], reverse=True)


def cleanup(*, keep: set[str] | None = None, older_than_hours: float = 0.0) -> dict[str, Any]:
    """删除孤立暂存文件，返回清理数量与释放空间（人类可读）。"""
    keep = keep or set()
    cutoff = time.time() - older_than_hours * 3600
    removed, freed = 0, 0
    for fp in root().glob("*"):
        if not fp.is_file() or fp.name in keep:
            continue
        try:
            if older_than_hours > 0 and fp.stat().st_mtime > cutoff:
                continue
            freed += fp.stat().st_size
            fp.unlink()
            removed += 1
        except OSError:
            continue
    return {"removed": removed, "freed_bytes": freed, "freed": _human_size(freed)}


def _human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        f = float(value)
        return f if f == f and f not in (float("inf"), float("-inf")) else default
    except (TypeError, ValueError):
        return default


def _parse_rate(value: Any, default: float = 0.0) -> float:
    text = str(value or "")
    if "/" in text:
        num, _, den = text.partition("/")
        try:
            den_f = float(den)
            return float(num) / den_f if den_f else default
        except ValueError:
            return default
    return _as_float(text, default)


def detail_probe(path: Path, ffmpeg_override: str | None = None) -> dict[str, Any]:
    """ffprobe 详细探测：分辨率 / 帧率 / 总帧数 / 时长 / 编码 / 容器 / 音轨。

    与 ``media.probe`` 的差异：额外给出 ``nb_frames``、``codec``、``container``、
    ``fps_label``，用于导入界面即时展示与帧工坊预估帧数。
    """
    probe_exe = media_service.ffprobe_path(ffmpeg_override)
    if not probe_exe:
        raise RuntimeError("未检测到 ffprobe，请在「设置 → 工具」中配置 ffmpeg 路径")
    cmd = [
        probe_exe, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=90, check=False, creationflags=_create_no_window(),
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "媒体探测失败").strip()[-800:])
    raw = json.loads(proc.stdout or "{}")
    streams = raw.get("streams") or []
    fmt = raw.get("format") or {}
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video and not audio:
        raise RuntimeError("文件中没有可读取的媒体流，请确认是有效的视频 / 音频 / 图片")

    duration = _as_float(video.get("duration") if video else None) or _as_float(fmt.get("duration"))
    rate_label = (video or {}).get("avg_frame_rate") or (video or {}).get("r_frame_rate") or ""
    fps = _parse_rate(rate_label) or _parse_rate((video or {}).get("r_frame_rate"), 25.0)
    if fps <= 0:
        fps = 25.0
    raw_nb = (video or {}).get("nb_frames")
    nb_frames = int(raw_nb) if str(raw_nb).isdigit() else (max(1, round(duration * fps)) if duration > 0 else 0)
    if duration <= 0 and nb_frames:
        duration = nb_frames / fps

    return {
        "filename": path.name.split("_", 1)[-1],
        "size": int(fmt.get("size") or path.stat().st_size),
        "width": int((video or {}).get("width") or 0),
        "height": int((video or {}).get("height") or 0),
        "fps": round(fps, 6),
        "fps_label": rate_label or str(fps),
        "duration": round(duration, 4),
        "nb_frames": nb_frames,
        "codec": (video or {}).get("codec_name") or (audio or {}).get("codec_name") or "unknown",
        "pix_fmt": (video or {}).get("pix_fmt") or "",
        "container": str(fmt.get("format_name") or "").split(",")[0],
        "has_video": video is not None,
        "has_audio": audio is not None,
        "video_codec": (video or {}).get("codec_name"),
        "audio_codec": (audio or {}).get("codec_name"),
    }


def inspect(path: Path, upload_id: str, ffmpeg_override: str | None = None) -> dict[str, Any]:
    """落盘后的统一返回体：文件信息 + 探测结果（探测失败不阻断上传）。"""
    name = upload_id.split("_", 1)[-1]
    media_type = guess_media_type(path.suffix.lower())
    result: dict[str, Any] = {
        "upload_id": upload_id,
        "name": name,
        "size": path.stat().st_size,
        "ext": path.suffix.lower(),
        "media_type": media_type,
        "supported": media_type is not None,
        "probe": None,
        "probe_error": None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    try:
        result["probe"] = detail_probe(path, ffmpeg_override)
    except Exception as exc:  # noqa: BLE001 - 探测失败只做提示，不阻断导入
        result["probe_error"] = str(exc)
    return result


def referenced_upload_ids() -> set[str]:
    """帧工坊项目仍在引用的 upload_id，清理暂存时必须保留。"""
    from app.services import frame_studio

    return frame_studio.referenced_uploads()
