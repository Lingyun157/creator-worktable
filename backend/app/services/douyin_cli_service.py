"""抖音开放 CLI 的工作台封装。

CLI 由抖音开放平台官方安装脚本部署在本机 D 盘，所有命令返回结构化 JSON。
本模块只负责定位可执行文件、执行白名单命令、解析结果与临时保管二维码路径；
不保存 token、不打印账号凭据，也不代替用户确认登录。
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.settings_service import SettingsService

#: 二维码句柄有效期（秒）。抖音返回的二维码本身有效期更短，这里只做兜底。
_QR_TTL = 600

#: 能力检测结果缓存（秒）。help/version 不联网但每次都要起子进程，无需频繁探测。
_CAPABILITY_TTL = 3600

#: 要探测的写命令：能力名 -> (命令组, 子命令)。官方规划有这些命令，
#: 但 Windows v1.0.12 的二进制尚未编译进来，所以必须按实际安装包的 help 判断。
_WRITE_COMMANDS: dict[str, tuple[str, str]] = {
    "video_publish": ("video", "publish"),
    "video_upload": ("video", "upload"),
    "comment_create": ("comment", "create"),
    "comment_reply": ("comment", "reply"),
}
_EXTRA_GROUPS = ("comment", "search", "history", "avatar", "high-code-avatar")

_qr_lock = threading.Lock()
_qr_sessions: dict[str, dict[str, Any]] = {}
_cap_lock = threading.Lock()
_cap_cache: dict[str, tuple[float, dict[str, Any]]] = {}


class DouyinCliService:
    """只读接入抖音开放 CLI（授权、作品与收藏查询）。"""

    def __init__(self, db) -> None:
        self.settings = SettingsService(db)

    # ------------------------------------------------------------------
    # 可执行文件与执行
    # ------------------------------------------------------------------

    def resolve(self) -> Path:
        raw = self.settings.get("tools.douyin_cli_path") or "D:/douyin-open-cli/bin/douyin-open-cli.exe"
        path = Path(str(raw)).expanduser()
        if not path.is_file():
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                "抖音CLI 不可用：未找到可执行文件，请在「设置 → 创作工具」中配置路径",
            )
        return path

    def available(self) -> bool:
        try:
            self.resolve()
            return True
        except AppError:
            return False

    def _env(self) -> dict[str, str]:
        env = os.environ.copy()
        # 安装时把配置放在 D 盘，所有调用复用同一目录，避免登录态漂移。
        env["DOUYIN_OPEN_CLI_CONFIG_DIR"] = "D:/douyin-open-cli/config"
        return env

    def _run(self, *args: str, timeout: int = 120) -> dict[str, Any]:
        exe = self.resolve()
        cmd = [str(exe), *args]
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=self._env(),
                **kwargs,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"抖音CLI 命令超时（{timeout}s）") from exc

        raw = (proc.stdout or "").strip()
        if not raw:
            detail = (proc.stderr or "").strip()[-500:]
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                f"抖音CLI 没有返回结果：{detail or f'exit={proc.returncode}'}",
            )
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            # CLI 可能把升级提示写到 stdout 前面，尝试截取最外层 JSON。
            start, end = raw.find("{"), raw.rfind("}")
            if start < 0 or end <= start:
                raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "抖音CLI 返回了无法解析的结果")
            try:
                payload = json.loads(raw[start : end + 1])
            except json.JSONDecodeError as exc:
                raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "抖音CLI 返回了无法解析的结果") from exc
        if not isinstance(payload, dict):
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "抖音CLI 返回结果格式异常")
        return payload

    @staticmethod
    def _ok_data(payload: dict[str, Any]) -> dict[str, Any]:
        """保留服务端 `ok=false` 时的原始 data，供页面显示具体原因。"""
        data = payload.get("data")
        return data if isinstance(data, dict) else {"raw": data}

    def _run_text(self, *args: str, timeout: int = 30) -> str:
        """执行 help/version 这类返回纯文本、不联网的只读命令。"""
        exe = self.resolve()
        cmd = [str(exe), *args]
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=self._env(),
                **kwargs,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"抖音CLI 命令超时（{timeout}s）") from exc
        return "\n".join(part for part in (proc.stdout or "", proc.stderr or "") if part)

    @staticmethod
    def _parse_commands(help_text: str) -> list[str]:
        """从 cobra 风格 help 的 Available Commands 区块提取子命令名。"""
        commands: list[str] = []
        in_block = False
        for line in help_text.splitlines():
            stripped = line.strip()
            if stripped.startswith("Available Commands:"):
                in_block = True
                continue
            if not in_block:
                continue
            if not stripped:
                if commands:
                    break
                continue
            parts = stripped.split()
            if parts and not parts[0].startswith("-"):
                commands.append(parts[0])
        return commands

    def capabilities(self, refresh: bool = False) -> dict[str, Any]:
        """检测本机 CLI 真实命令树，判断是否已开放投稿/评论等写能力。

        只执行 `--version` 与 `--help`，不登录、不访问抖音接口、不改变授权状态。
        官方 Skill 文档中描述的写命令尚未编译进 Windows v1.0.12 的二进制，
        因此这里以实际安装包的 help 为准，避免文档超前导致误判。
        """
        exe = str(self.resolve())
        with _cap_lock:
            cached = _cap_cache.get(exe)
            if cached and not refresh and time.time() - cached[0] < _CAPABILITY_TTL:
                return dict(cached[1])

        version_match = re.search(r"\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?", self._run_text("--version"))
        version = version_match.group(0) if version_match else "unknown"
        groups = self._parse_commands(self._run_text("--help"))

        commands: dict[str, list[str]] = {}
        for group in ("video", "comment", "search", "history", "user", *_EXTRA_GROUPS):
            if group in groups and group not in commands:
                commands[group] = self._parse_commands(self._run_text(group, "--help"))

        write = {
            name: sub in commands.get(group, [])
            for name, (group, sub) in _WRITE_COMMANDS.items()
        }
        result: dict[str, Any] = {
            "version": version,
            "groups": groups,
            "commands": commands,
            "write": write,
            "readonly_only": not any(write.values()),
            "available_extra_groups": [group for group in _EXTRA_GROUPS if group in groups],
            "detected_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        with _cap_lock:
            _cap_cache[exe] = (time.time(), result)
        return dict(result)

    @staticmethod
    def clear_capability_cache() -> None:
        with _cap_lock:
            _cap_cache.clear()

    # ------------------------------------------------------------------
    # 授权
    # ------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        return self._ok_data(self._run("auth", "status"))

    def login_begin(self) -> dict[str, Any]:
        payload = self._run("auth", "login", "--begin", timeout=180)
        data = self._ok_data(payload)
        status = str(data.get("status") or "")
        result: dict[str, Any] = {
            "ok": bool(payload.get("ok")),
            "status": status,
            "expires_at": data.get("expires_at"),
            "retry_after_seconds": data.get("retry_after_seconds"),
        }
        qr_path = data.get("qr_image_path")
        if qr_path and Path(str(qr_path)).is_file():
            token = secrets.token_urlsafe(18)
            with _qr_lock:
                self._prune_qr()
                _qr_sessions[token] = {"path": str(qr_path), "created": time.time()}
            result["qr_token"] = token
        return result

    def login_complete(self) -> dict[str, Any]:
        payload = self._run("auth", "login", "--complete", timeout=180)
        data = self._ok_data(payload)
        if str(data.get("status") or "") == "success" or payload.get("ok"):
            self.clear_qr_sessions()
        return {
            "ok": bool(payload.get("ok")),
            "status": data.get("status"),
            "logged_in": bool(data.get("logged_in")),
        }

    def logout(self) -> dict[str, Any]:
        payload = self._run("auth", "logout")
        self.clear_qr_sessions()
        return {"ok": bool(payload.get("ok"))}

    @staticmethod
    def _prune_qr() -> None:
        now = time.time()
        for token, info in list(_qr_sessions.items()):
            if now - float(info.get("created", 0)) > _QR_TTL:
                _qr_sessions.pop(token, None)

    @staticmethod
    def clear_qr_sessions() -> None:
        with _qr_lock:
            _qr_sessions.clear()

    def qr_image(self, token: str) -> Path:
        """按一次性句柄取二维码图片，避免把任意本地路径暴露给前端。"""
        with _qr_lock:
            self._prune_qr()
            info = _qr_sessions.get(token)
        if not info:
            raise AppError(ErrorCode.NOT_FOUND, "二维码已过期，请重新发起登录")
        path = Path(str(info["path"]))
        if not path.is_file() or path.suffix.lower() != ".png":
            raise AppError(ErrorCode.NOT_FOUND, "二维码文件已失效，请重新发起登录")
        return path

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    @staticmethod
    def _stringify_large_ints(value: Any) -> Any:
        """把超过 JS 安全整数范围的 ID 转成字符串，避免前端丢精度。"""
        if isinstance(value, int) and not isinstance(value, bool) and abs(value) > 2**53:
            return str(value)
        if isinstance(value, dict):
            return {key: DouyinCliService._stringify_large_ints(item) for key, item in value.items()}
        if isinstance(value, list):
            return [DouyinCliService._stringify_large_ints(item) for item in value]
        return value

    def video_list(self, count: int, min_time: int = 0, max_time: int = 0) -> dict[str, Any]:
        args = ["video", "list", "--count", str(count)]
        if min_time > 0:
            args += ["--min-time", str(min_time)]
        if max_time > 0:
            args += ["--max-time", str(max_time)]
        return self._stringify_large_ints(self._ok_data(self._run(*args, timeout=180)))

    def video_text(self, video_id: str) -> dict[str, Any]:
        # 19 位 ID 由前端以字符串传入，这里校验为纯数字后原样交给 CLI。
        try:
            normalized = str(int(str(video_id).strip()))
        except (TypeError, ValueError) as exc:
            raise AppError(ErrorCode.VALIDATION_ERROR, "作品 ID 必须是数字") from exc
        return self._ok_data(self._run("video", "text", "--video-id", normalized, timeout=180))

    def favorites(self, count: int, min_time: int = 0, max_time: int = 0) -> dict[str, Any]:
        args = ["user", "favorites", "--count", str(count)]
        if min_time > 0:
            args += ["--min-time", str(min_time)]
        if max_time > 0:
            args += ["--max-time", str(max_time)]
        return self._stringify_large_ints(self._ok_data(self._run(*args, timeout=180)))
