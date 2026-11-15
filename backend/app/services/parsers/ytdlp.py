"""yt-dlp 调用封装：真实解析的统一执行入口。"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import config

logger = logging.getLogger(__name__)


def _normalize_cookies(cookies: str) -> str:
    """规范化 cookie 字符串：中文分号→英文分号，去除多余空白。"""
    return cookies.replace("；", ";").replace("；", ";").replace("\n", ";").strip()


def _cookie_domain(url: str) -> str:
    """从目标 URL 推导 cookie 域名（Netscape 格式，前导点表示包含子域）。

    例：``https://www.bilibili.com/video/BV1xx`` -> ``.bilibili.com``
    这样 ``api.bilibili.com`` 等子域请求同样能带上 Cookie。
    """
    from urllib.parse import urlparse

    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    if not host:
        return ""
    if host.startswith("www."):
        host = host[4:]
    return f".{host}"


def _resolve_temp_dir() -> Path | None:
    """解析用户配置的临时目录（设置项 storage.temp_dir）。

    该设置项此前只有 getter、没有任何消费方，用户改了不生效（死设置）。
    yt-dlp 的 Cookie 临时文件是主要临时产物，这里让它落到用户指定目录；
    读取失败时返回 None，回退系统临时目录。
    """
    try:
        from app.db.session import SessionLocal
        from app.services.settings_service import SettingsService

        db = SessionLocal()
        try:
            return SettingsService(db).temp_dir()
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - 设置不可用时静默回退
        logger.debug("读取 storage.temp_dir 失败，使用系统临时目录", exc_info=True)
        return None


def _write_cookie_file(cookies: str, domain: str = "") -> str | None:
    """把 cookie 字符串写成 Netscape 格式临时文件，返回路径。

    yt-dlp 推荐用 ``--cookies`` 文件而非 ``--add-header``，
    前者能正确处理多域名、过期时间等字段。

    ``domain`` 必须是真实域名（如 ``.bilibili.com``）；为空或无法推导时
    返回 None —— 写一个永远匹配不上的假域名（如 ``.domain``）会让
    Cookie 静默失效，比不传更糟。
    """
    if not domain:
        logger.warning("无法从 URL 推导 cookie 域名，本次不携带 Cookie")
        return None
    lines = ["# Netscape HTTP Cookie File"]
    for pair in _normalize_cookies(cookies).split(";"):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        name, value = pair.split("=", 1)
        lines.append(f"{domain}\tTRUE\t/\tFALSE\t0\t{name.strip()}\t{value}")
    if len(lines) == 1:
        logger.warning("Cookie 字符串解析后无有效键值对，本次不携带 Cookie")
        return None

    # 落到用户配置的临时目录（storage.temp_dir），使该设置真正生效
    target_dir = _resolve_temp_dir()
    if target_dir is not None:
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_", dir=str(target_dir))
        except OSError:
            logger.warning("临时目录不可写，回退系统临时目录：%s", target_dir, exc_info=True)
            fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")
    else:
        fd, path = tempfile.mkstemp(suffix=".txt", prefix="yt_cookies_")

    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return path


class YtDlpUnavailable(RuntimeError):
    """yt-dlp 不存在或不可执行。"""


def _resolve_command() -> list[str]:
    """返回调用 yt-dlp 的命令前缀。"""
    exe = config.resolve_ytdlp()
    if exe:
        return [exe]
    # 冻结态下 sys.executable 指向本程序 exe，`-m yt_dlp` 只会再次拉起自己。
    # 分发版必须自带 bin/yt-dlp.exe，缺失时明确报错而不是执行一条错误命令。
    if getattr(sys, "frozen", False):
        raise YtDlpUnavailable("未找到 yt-dlp（应随程序放置于 bin/yt-dlp.exe）")
    # 开发态退化为 python -m yt_dlp
    try:
        import yt_dlp  # noqa: F401
    except ImportError as exc:
        raise YtDlpUnavailable("未安装 yt-dlp") from exc
    return [sys.executable, "-m", "yt_dlp"]


def ytdlp_version() -> str | None:
    try:
        cmd = _resolve_command() + ["--version"]
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15, check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip().splitlines()[0]
    except (YtDlpUnavailable, OSError, subprocess.SubprocessError):
        return None
    return None


def is_available() -> bool:
    try:
        _resolve_command()
        return True
    except YtDlpUnavailable:
        return False


def run_json(
    url: str,
    *,
    timeout: int = 30,
    playlist_limit: int = 50,
    cookies: str | None = None,
    user_agent: str | None = None,
) -> dict[str, Any]:
    """执行 `yt-dlp -J`，返回解析出的 info dict。"""
    cmd = _resolve_command() + [
        "-J",
        "--no-warnings",
        "--ignore-config",
        f"--playlist-end={playlist_limit}",
        "--socket-timeout",
        str(timeout),
        # 解析通道必须限制 yt-dlp 内部重试：默认值会一直重试到子进程被
        # 硬超时杀掉（原实现 60s），把整条解析链路的预算吃光。
        "--retries",
        "2",
        "--extractor-retries",
        "1",
    ]
    if user_agent:
        cmd += ["--user-agent", user_agent]

    cookie_file: str | None = None
    if cookies:
        cookie_file = _write_cookie_file(cookies, _cookie_domain(url))
        if cookie_file:
            cmd += ["--cookies", cookie_file]
    cmd.append(url)

    logger.debug("执行 yt-dlp 解析：%s", url)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            # 硬超时与 socket-timeout 对齐，不再 max(timeout*2, 30)：
            # 那会让单次解析最坏撑到 60s，前端 30s 必然先超时
            timeout=max(1, timeout),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise YtDlpUnavailable("yt-dlp 解析超时") from exc
    except OSError as exc:
        raise YtDlpUnavailable(f"无法执行 yt-dlp：{exc}") from exc
    finally:
        if cookie_file:
            try:
                os.unlink(cookie_file)
            except OSError:
                pass

    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip().splitlines()
        msg = stderr[-1] if stderr else f"yt-dlp 退出码 {proc.returncode}"
        # 抖音 cookie 过期时给出更友好的提示
        if "Fresh cookies" in msg or "cookies" in msg.lower():
            msg = "Cookie 已过期或不完整，请在「设置 → 下载」重新填写最新的 Cookie"
        raise YtDlpUnavailable(msg)

    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise YtDlpUnavailable("yt-dlp 返回内容无法解析") from exc


_PROGRESS_RE = re.compile(r"\[download\]\s+([\d.]+)%\s+of\s+~?\s*([\d.]+)(\w+)(?:\s+at\s+([\d.]+)(\w+)/s)?(?:\s+ETA\s+(\S+))?")

_SIZE_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}


def _to_bytes(value: str, unit: str) -> int | None:
    try:
        return int(float(value) * _SIZE_UNITS.get(unit, 1))
    except (TypeError, ValueError):
        return None


def download(
    url: str,
    output_template: str,
    *,
    fmt: str = "bestvideo+bestaudio/best",
    timeout: int = 60,
    cookies: str | None = None,
    user_agent: str | None = None,
    extra_args: list[str] | None = None,
    on_progress: Callable[[float, int | None, int | None, int | None, float | None], None] | None = None,
    check_control: Callable[[], None] | None = None,
) -> str:
    """执行下载并流式上报进度，返回产出文件路径。

    `on_progress(percent, downloaded_bytes, total_bytes, speed, eta)`。
    """
    cmd = _resolve_command() + [
        "-o",
        output_template,
        "--no-warnings",
        "--ignore-config",
        "--no-playlist",
        "--newline",
        "--merge-output-format",
        "mp4",
        "--print",
        "after_move:filepath",
        "-f",
        fmt,
        "--socket-timeout",
        str(timeout),
        "--retries",
        "10",
        "--fragment-retries",
        "10",
        "--retry-sleep",
        "fragment:exp=1:3",
        "--concurrent-fragments",
        "4",
        "-N",
        "4",
    ]
    if user_agent:
        cmd += ["--user-agent", user_agent]

    cookie_file: str | None = None
    if cookies:
        cookie_file = _write_cookie_file(cookies, _cookie_domain(url))
        if cookie_file:
            cmd += ["--cookies", cookie_file]
    if extra_args:
        cmd += extra_args
    cmd.append(url)

    logger.debug("执行 yt-dlp 下载：%s", url)
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        raise RuntimeError(f"无法启动 yt-dlp：{exc}") from exc

    output_path: str | None = None
    tail: list[str] = []
    assert proc.stdout is not None
    try:
        for raw_line in proc.stdout:
            if check_control is not None:
                check_control()
            line = raw_line.rstrip("\n")
            if not line:
                continue
            tail.append(line)
            if len(tail) > 40:
                tail.pop(0)

            m = _PROGRESS_RE.search(line)
            if m and on_progress:
                percent = float(m.group(1))
                total = _to_bytes(m.group(2), m.group(3)) if m.group(2) else None
                speed = _to_bytes(m.group(4), m.group(5)) if m.group(4) else None
                eta = _parse_eta(m.group(6)) if m.group(6) else None
                downloaded = int(total * percent / 100) if total else None
                on_progress(percent, downloaded, total, speed, eta)
                continue

            candidate = line.strip()
            if candidate and (Path(candidate).exists() or candidate.endswith((".mp4", ".mkv", ".webm", ".mp3", ".m4a", ".jpg", ".png"))):
                output_path = candidate

        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise RuntimeError("下载超时") from None
    finally:
        if proc.poll() is None:
            proc.kill()
        if cookie_file:
            try:
                os.unlink(cookie_file)
            except OSError:
                pass

    if proc.returncode != 0:
        raise RuntimeError(tail[-1] if tail else f"yt-dlp 下载失败（退出码 {proc.returncode}）")

    if output_path and Path(output_path).exists():
        return output_path
    # 兜底：按模板目录找最新生成的文件
    parent = Path(output_template).parent
    if parent.exists():
        candidates = sorted(parent.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
        if candidates:
            return str(candidates[0])
    raise RuntimeError("yt-dlp 下载完成但未找到产出文件")


def _parse_eta(raw: str) -> float | None:
    parts = raw.strip().split(":")
    try:
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        return float(parts[0])
    except (ValueError, IndexError):
        return None
