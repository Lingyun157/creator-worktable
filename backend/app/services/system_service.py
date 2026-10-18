"""系统与合规服务：依赖自检、版本信息、更新检测、免责声明。

对应 docs/API.md 第五章「系统与合规 System」。
"""

from __future__ import annotations

import logging
import platform
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.core.utils import fmt_dt
from app.db.models import Setting
from app.services.settings_service import SettingsService, dump_value, load_value

logger = logging.getLogger(__name__)

_START_TIME = time.time()

# 依赖探测结果缓存（秒）
REDIS_CACHE_TTL = 30
UPDATE_CACHE_TTL = 6 * 3600
UPDATE_TIMEOUT = 8.0

_redis_cache: dict[str, Any] = {"at": 0.0, "data": None}
_update_cache: dict[str, Any] = {"at": 0.0, "data": None}

DISCLAIMER_VERSION = "1.0"
DISCLAIMER_TITLE = "使用声明与版权提示"
DISCLAIMER_CONTENT = (
    "本工具仅面向个人创作者的本地素材整理与学习研究使用。您通过本工具解析、下载或导入的所有素材，"
    "其著作权及相关权利均归原作者或原平台所有；本工具不提供、不存储、不传播任何受版权保护的内容。"
    "请勿将本工具用于商业搬运、批量盗链、二次侵权创作或任何违反平台规则与法律法规的用途。"
    "请在已获得授权或符合合理使用范围的前提下使用素材，并保留原作者署名与来源信息。"
    "因使用本工具产生的任何版权纠纷与法律责任，均由使用者自行承担。"
    "本工具完全在本地运行，不会上传您的素材文件、解析链接与创作数据。"
)

_DISCLAIMER_ACCEPTED_AT = "compliance.disclaimer_accepted_at"


# --------------------------------------------------------------------------
# 依赖探测
# --------------------------------------------------------------------------


def _redis_probe() -> dict[str, Any]:
    """探测 Redis 可用性与版本（异常即不可用，结果缓存 30 秒）。"""
    now = time.time()
    cached = _redis_cache["data"]
    if cached is not None and now - float(_redis_cache["at"] or 0.0) < REDIS_CACHE_TTL:
        return cached

    info: dict[str, Any] = {"available": False, "version": None}
    try:
        import redis

        client = redis.Redis.from_url(
            config.redis_url,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )
        client.ping()
        info["available"] = True
        try:
            server = client.info("server")
            info["version"] = server.get("redis_version")
        except Exception:  # noqa: BLE001 - 版本拿不到不影响可用性判定
            info["version"] = None
    except Exception:  # noqa: BLE001 - 连接失败即视为不可用
        info = {"available": False, "version": None}

    _redis_cache["at"] = now
    _redis_cache["data"] = info
    return info


def redis_available(refresh: bool = False) -> bool:
    """Redis 是否可用。"""
    if refresh:
        _redis_cache["data"] = None
    return bool(_redis_probe()["available"])


def effective_broker() -> str:
    """实际生效的任务执行引擎：celery / inline。"""
    try:
        from app.tasks.broker import resolve_mode

        return str(resolve_mode())
    except Exception:  # noqa: BLE001 - broker 模块不可用时回落到配置值
        logger.warning("任务引擎探测失败，回落到配置值 %s", config.task_broker, exc_info=True)
        return config.task_broker


def health(db: Session | None = None) -> dict[str, Any]:
    """服务健康与依赖探测（API.md 5.1）。"""
    from app.services import media
    from app.services.parsers import ytdlp

    ytdlp_ok = False
    ytdlp_ver: str | None = None
    try:
        ytdlp_ok = bool(ytdlp.is_available())
        if ytdlp_ok:
            ytdlp_ver = ytdlp.ytdlp_version()
    except Exception:  # noqa: BLE001
        logger.warning("yt-dlp 探测异常", exc_info=True)

    ffmpeg_exe = media.ffmpeg_path()
    ffmpeg_ver = media.ffmpeg_version() if ffmpeg_exe else None
    ffmpeg_ok = ffmpeg_exe is not None

    redis_info = _redis_probe()

    dependencies = [
        {
            "key": "yt_dlp",
            "name": "yt-dlp",
            "available": ytdlp_ok,
            "version": ytdlp_ver,
            "path": str(config.resolve_ytdlp()) if config.resolve_ytdlp() else None,
            "required": False,
            "hint": "" if ytdlp_ok else "未检测到 yt-dlp，将使用模拟解析；安装 yt-dlp 后可下载真实素材",
        },
        {
            "key": "ffmpeg",
            "name": "ffmpeg",
            "available": ffmpeg_ok,
            "version": ffmpeg_ver,
            "path": str(ffmpeg_exe) if ffmpeg_exe else None,
            "required": True,
            "hint": "" if ffmpeg_ok else "未检测到 ffmpeg，格式转换/截取/压缩/字幕提取不可用，请在「设置」中配置路径",
        },
        {
            "key": "redis",
            "name": "Redis",
            "available": bool(redis_info["available"]),
            "version": redis_info["version"],
            "path": None,
            "required": False,
            "hint": "" if redis_info["available"] else "未连接到 Redis，任务将使用进程内队列执行",
        },
    ]

    db_file = config.db_path
    db_size = 0
    try:
        if db_file.exists():
            db_size = db_file.stat().st_size
    except OSError:
        db_size = 0

    return {
        "status": "ok" if all(d["available"] for d in dependencies if d["required"]) else "degraded",
        "version": config.version,
        "uptime": round(time.time() - _START_TIME, 1),
        "mock_mode": not ytdlp_ok,
        "dependencies": dependencies,
        "task_broker": effective_broker(),
        "db": {
            "path": str(db_file),
            "size": db_size,
            "alembic_version": None,  # 项目使用 create_all 建表，未接入 alembic
        },
    }


# --------------------------------------------------------------------------
# 版本与更新
# --------------------------------------------------------------------------


def _build_id() -> str:
    """用应用包最后修改时间作为构建号。"""
    try:
        import app as app_pkg

        mtime = Path(str(app_pkg.__file__)).stat().st_mtime
        return datetime.fromtimestamp(mtime).strftime("%Y%m%d")
    except (OSError, AttributeError):
        return datetime.now().strftime("%Y%m%d")


def version_info() -> dict[str, Any]:
    """版本信息（API.md 5.2）。"""
    return {
        "version": config.version,
        "build": _build_id(),
        "python": platform.python_version(),
        "platform": f"{platform.system()}-{platform.release()}",
    }


def _version_tuple(raw: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in str(raw).split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _update_url(db: Session | None) -> str:
    if db is not None:
        return str(SettingsService(db).get("system.update_url") or "")
    from app.services.settings_service import SETTING_DEFAULTS

    return str(SETTING_DEFAULTS.get("system.update_url") or "")


def check_update(force: bool = False, db: Session | None = None) -> dict[str, Any]:
    """检测新版本（API.md 5.3），结果缓存 6 小时；失败抛 70002。"""
    now = time.time()
    cached = _update_cache["data"]
    if not force and cached is not None and now - float(_update_cache["at"] or 0.0) < UPDATE_CACHE_TTL:
        return cached

    url = _update_url(db)
    if not url:
        raise AppError(ErrorCode.UPDATE_CHECK_FAILED, "未配置版本检查地址（system.update_url）")

    try:
        with httpx.Client(timeout=UPDATE_TIMEOUT, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
            payload = resp.json()
        if not isinstance(payload, dict):
            raise ValueError("返回内容不是 JSON 对象")
    except Exception as exc:  # noqa: BLE001 - 统一转换为 70002
        logger.warning("版本检查失败：%s", exc)
        raise AppError(ErrorCode.UPDATE_CHECK_FAILED, f"版本检查失败：{exc}") from exc

    current = str(config.version)
    latest = str(payload.get("version") or payload.get("latest_version") or current)
    published_at = payload.get("published_at")
    data = {
        "current_version": current,
        "latest_version": latest,
        "has_update": _version_tuple(latest) > _version_tuple(current),
        "release_notes": payload.get("release_notes") or payload.get("notes") or "",
        "download_url": payload.get("download_url") or payload.get("url"),
        "published_at": published_at if isinstance(published_at, str) else fmt_dt(published_at),
        "checked_at": fmt_dt(datetime.now()),
    }
    _update_cache["at"] = now
    _update_cache["data"] = data
    return data


# --------------------------------------------------------------------------
# 免责声明
# --------------------------------------------------------------------------


def _read_extra(db: Session, key: str) -> Any:
    """读取未登记在 SETTING_DEFAULTS 的内部设置项。"""
    row = db.get(Setting, key)
    return load_value(row.value) if row is not None else None


def _write_extra(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value=dump_value(value)))
    else:
        row.value = dump_value(value)
        row.updated_at = datetime.now()
    db.flush()


def disclaimer(db: Session) -> dict[str, Any]:
    """免责声明正文与确认状态（API.md 5.4）。"""
    settings = SettingsService(db)
    return {
        "version": str(settings.get("compliance.disclaimer_version") or DISCLAIMER_VERSION),
        "title": DISCLAIMER_TITLE,
        "content": DISCLAIMER_CONTENT,
        "accepted": bool(settings.get("compliance.disclaimer_accepted")),
        "accepted_at": _read_extra(db, _DISCLAIMER_ACCEPTED_AT),
    }


def accept_disclaimer(db: Session, version: str | None = None, accepted: bool = True) -> dict[str, Any]:
    """确认免责声明（API.md 5.5）。"""
    if not accepted:
        return {"accepted": False, "accepted_at": None}

    ver = str(version or DISCLAIMER_VERSION)
    SettingsService(db).update(
        {
            "compliance.disclaimer_accepted": True,
            "compliance.disclaimer_version": ver,
        }
    )
    now = datetime.now()
    _write_extra(db, _DISCLAIMER_ACCEPTED_AT, fmt_dt(now))
    db.commit()
    return {"accepted": True, "accepted_at": fmt_dt(now)}


def disk_info() -> dict[str, Any]:
    """下载目录所在磁盘概况（辅助展示）。"""
    from app.core.utils import disk_usage_info

    return disk_usage_info(config.download_path)


# --------------------------------------------------------------------------
# 本地路径选择（弹出系统对话框）
# --------------------------------------------------------------------------


def pick_path(initial_dir: str | None = None, mode: str = "directory") -> dict[str, Any]:
    """调用系统原生文件/目录选择对话框，返回选中的绝对路径。

    mode: "directory" 选择目录；"file" 选择单个文件；"files" 选择多个文件。
    仅在本机桌面环境可用；无 GUI 时返回 canceled=True。
    """
    import tkinter as tk
    from tkinter import filedialog

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        # 让对话框置顶
        root.attributes("-topmost", True)
        initial = initial_dir or str(Path.home())

        if mode == "file":
            chosen = filedialog.askopenfilename(
                title="选择文件", initialdir=initial, parent=root
            )
            paths = [chosen] if chosen else []
        elif mode == "files":
            chosen = filedialog.askopenfilenames(
                title="选择文件（可多选）", initialdir=initial, parent=root
            )
            paths = list(chosen) if chosen else []
        else:
            chosen = filedialog.askdirectory(
                title="选择目录", initialdir=initial, mustexist=True, parent=root
            )
            paths = [chosen] if chosen else []

        return {
            "canceled": len(paths) == 0,
            "paths": paths,
        }
    except Exception as exc:  # noqa: BLE001 - 无 GUI 或对话框异常时降级
        logger.warning("弹出系统路径选择对话框失败：%s", exc)
        return {"canceled": True, "paths": [], "error": str(exc)}
    finally:
        if root is not None:
            try:
                root.destroy()
            except Exception:  # noqa: BLE001
                pass
