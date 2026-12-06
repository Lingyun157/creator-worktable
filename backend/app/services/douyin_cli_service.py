"""抖音开放 CLI 的工作台封装。

CLI 由抖音开放平台官方安装脚本部署在本机 D 盘，所有命令返回结构化 JSON。
本模块只负责定位可执行文件、执行白名单命令、解析结果与临时保管二维码路径；
不保存 token、不打印账号凭据，也不代替用户确认登录。
"""

from __future__ import annotations

import json
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.settings_service import SettingsService

#: 二维码句柄有效期（秒）。抖音返回的二维码本身有效期更短，这里只做兜底。
_QR_TTL = 600

_qr_lock = threading.Lock()
_qr_sessions: dict[str, dict[str, Any]] = {}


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

    def video_list(self, count: int, min_time: int = 0, max_time: int = 0) -> dict[str, Any]:
        args = ["video", "list", "--count", str(count)]
        if min_time > 0:
            args += ["--min-time", str(min_time)]
        if max_time > 0:
            args += ["--max-time", str(max_time)]
        return self._ok_data(self._run(*args, timeout=180))

    def video_text(self, video_id: int) -> dict[str, Any]:
        return self._ok_data(self._run("video", "text", "--video-id", str(video_id), timeout=180))

    def favorites(self, count: int, min_time: int = 0, max_time: int = 0) -> dict[str, Any]:
        args = ["user", "favorites", "--count", str(count)]
        if min_time > 0:
            args += ["--min-time", str(min_time)]
        if max_time > 0:
            args += ["--max-time", str(max_time)]
        return self._ok_data(self._run(*args, timeout=180))
