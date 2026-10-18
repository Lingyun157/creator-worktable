"""文件系统与格式化的通用工具：命名模板、路径校验、打开文件夹、剪贴板等。"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

from app.core.constants import (
    ILLEGAL_FILENAME_CHARS,
    MAX_FILENAME_LENGTH,
    ErrorCode,
)
from app.core.errors import AppError, file_missing, invalid_path, path_not_writable

# ---------------- 格式化 ----------------


def human_size(num: int | float | None) -> str:
    if num is None:
        return "0 B"
    n = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(n)} B"
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def human_duration(seconds: float | None) -> str:
    if not seconds or seconds <= 0:
        return "00:00"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def fmt_dt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M:%S") if dt else None


def parse_date(value: str, *, end_of_day: bool = False) -> datetime:
    """把 `YYYY-MM-DD` 解析为 datetime；end_of_day=True 时取当天 23:59:59。"""
    try:
        base = datetime.strptime(value.strip(), "%Y-%m-%d")
    except (ValueError, AttributeError) as exc:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"日期格式应为 YYYY-MM-DD：{value}") from exc
    if end_of_day:
        return base + timedelta(days=1) - timedelta(seconds=1)
    return base


# ---------------- 文件名与模板 ----------------

_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


def sanitize_filename(name: str, max_length: int = MAX_FILENAME_LENGTH) -> tuple[str, list[str]]:
    """返回 (清洗后的名字, 被替换掉的非法字符列表)。"""
    removed: list[str] = []
    out_chars: list[str] = []
    for ch in name:
        if ch in ILLEGAL_FILENAME_CHARS or ord(ch) < 32:
            if ch not in removed:
                removed.append(ch)
            out_chars.append("_")
        else:
            out_chars.append(ch)
    cleaned = "".join(out_chars)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if len(cleaned) > max_length:
        digest = hashlib.md5(name.encode("utf-8")).hexdigest()[:8]
        cleaned = cleaned[: max_length - 9].rstrip() + "_" + digest
    return (cleaned or "untitled", removed)


def render_naming_template(
    template: str,
    *,
    title: str,
    author: str = "",
    quality: str = "",
    platform: str = "",
    index: int | None = None,
    content_id: str = "",
    when: datetime | None = None,
) -> tuple[str, list[str]]:
    """渲染命名模板，返回 (文件名主体, 未知占位符列表)。"""
    when = when or datetime.now()
    values = {
        "title": title or "未命名",
        "author": author or "未知作者",
        "quality": quality or "",
        "platform": platform or "",
        "date": when.strftime("%Y%m%d"),
        "time": when.strftime("%H%M%S"),
        "index": f"{index:02d}" if index is not None else "",
        "id": content_id or "",
    }
    unknown = [k for k in _PLACEHOLDER_RE.findall(template) if k not in values]

    def _sub(m: re.Match[str]) -> str:
        key = m.group(1)
        return str(values.get(key, ""))

    rendered = _PLACEHOLDER_RE.sub(_sub, template)
    # 清理因占位符为空导致的多余分隔符
    rendered = re.sub(r"[-_]{2,}", "-", rendered).strip("-_ ")
    cleaned, _ = sanitize_filename(rendered)
    return cleaned, unknown


def unique_path(path: Path) -> Path:
    """若目标已存在，追加 (1)、(2) 后缀。"""
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    for i in range(1, 1000):
        cand = parent / f"{stem} ({i}){suffix}"
        if not cand.exists():
            return cand
    return parent / f"{stem}_{hashlib.md5(str(path).encode()).hexdigest()[:6]}{suffix}"


# ---------------- 路径校验 ----------------

def ensure_dir(path: Path) -> Path:
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise path_not_writable(str(path)) from exc
    return path


def validate_target_dir(raw: str, *, create: bool = False) -> Path:
    """校验目录可用，返回规范化 Path。"""
    if not raw or not str(raw).strip():
        raise invalid_path("目录路径不能为空")
    path = Path(raw).expanduser()
    try:
        path = path.resolve()
    except OSError as exc:
        raise invalid_path(f"路径无法解析：{raw}") from exc

    if path.exists():
        if not path.is_dir():
            raise invalid_path(f"路径不是目录：{path}")
    elif create:
        ensure_dir(path)
    else:
        raise invalid_path(f"路径不存在：{path}")

    if not os.access(path, os.W_OK):
        raise path_not_writable(str(path))
    return path


def path_writable_info(raw: str) -> dict:
    path = Path(raw).expanduser()
    info: dict = {
        "path": str(path),
        "exists": path.exists(),
        "created": False,
        "writable": False,
        "is_dir": path.is_dir() if path.exists() else True,
        "free_space": None,
        "error": None,
    }
    try:
        if not path.exists():
            path.mkdir(parents=True, exist_ok=True)
            info["created"] = True
            info["exists"] = True
        info["writable"] = os.access(path, os.W_OK)
        usage = shutil.disk_usage(str(path))
        info["free_space"] = usage.free
    except OSError as exc:
        info["error"] = str(exc)
    return info


def disk_usage_info(path: str | Path) -> dict:
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        usage = shutil.disk_usage(str(p))
    except OSError:
        return {"path": str(p), "total": 0, "used": 0, "free": 0, "usage_percent": 0.0}
    percent = round(usage.used / usage.total * 100, 1) if usage.total else 0.0
    return {
        "path": str(p),
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "usage_percent": percent,
    }


def check_disk_space(target_dir: Path, required_bytes: int) -> None:
    """磁盘空间不足时抛 DISK_FULL。"""
    try:
        usage = shutil.disk_usage(str(target_dir if target_dir.exists() else target_dir.parent))
    except OSError:
        return
    if usage.free < required_bytes:
        raise AppError(
            ErrorCode.DISK_FULL,
            f"磁盘空间不足：需要 {human_size(required_bytes)}，可用 {human_size(usage.free)}",
        )


# ---------------- 系统集成 ----------------

def open_in_explorer(path: str | Path, *, select: bool = True) -> bool:
    """在系统文件管理器中打开目录并选中文件。"""
    p = Path(path)
    target = p if p.exists() else p.parent
    if not target.exists():
        raise file_missing(str(p))
    try:
        if sys.platform == "win32":
            if select and p.is_file():
                subprocess.Popen(["explorer", "/select,", str(p)])
            else:
                os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            args = ["open", "-R", str(p)] if select and p.is_file() else ["open", str(target)]
            subprocess.Popen(args)
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return True
    except OSError:
        return False


def copy_to_clipboard(text: str) -> bool:
    """复制文本到系统剪贴板（纯本地，不影响跨平台降级）。"""
    try:
        if sys.platform == "win32":
            CF_UNICODETEXT = 13
            GMEM_MOVEABLE = 0x0002
            kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
            user32 = ctypes.windll.user32  # type: ignore[attr-defined]
            if not user32.OpenClipboard(None):
                return False
            try:
                user32.EmptyClipboard()
                buf = ctypes.create_unicode_buffer(text)
                size = ctypes.sizeof(buf)
                handle = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
                if not handle:
                    return False
                ptr = kernel32.GlobalLock(handle)
                ctypes.memmove(ptr, buf, size)
                kernel32.GlobalUnlock(handle)
                user32.SetClipboardData(CF_UNICODETEXT, handle)
            finally:
                user32.CloseClipboard()
            return True
        if sys.platform == "darwin":
            proc = subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=False)
            return proc.returncode == 0
        proc = subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=False)
        return proc.returncode == 0
    except Exception:  # noqa: BLE001 - 剪贴板失败不应影响主流程
        return False


def safe_stat_size(path: str | Path) -> int:
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0


def dir_total_size(path: str | Path) -> tuple[int, int]:
    """返回 (总字节数, 文件数)。"""
    root = Path(path)
    if not root.exists():
        return 0, 0
    total = 0
    count = 0
    for p in root.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
                count += 1
            except OSError:
                continue
    return total, count
