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

#: 要探测的写命令：能力名 -> (命令组, 子命令)。官方 v1.0.6 包含这些命令，
#: 而 v1.0.12 是缩减版；能力以实际安装包的 help 为准，不按版本号猜测。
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
    """接入抖音开放 CLI（授权、查询、投稿与评论互动）。"""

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
        官方不同版本的命令树差异很大（v1.0.6 有投稿/评论，v1.0.12 缩减为只读），
        因此这里以实际安装包的 help 为准，避免按版本号猜测能力。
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

    # ------------------------------------------------------------------
    # 投稿与评论：预览只加 --dry-run；只有用户确认后才传 --yes。
    # ------------------------------------------------------------------

    _VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm"}
    _IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
    _MAX_VIDEO_BYTES = 2 * 1024**3
    _MAX_IMAGE_BYTES = 300 * 1024**2

    @classmethod
    def _local_file(cls, raw: str, kind: str) -> tuple[str, int]:
        """校验投稿素材：必须是存在的普通文件，类型与大小在允许范围内。"""
        path = Path(raw).expanduser()
        if not path.is_absolute():
            raise AppError(ErrorCode.VALIDATION_ERROR, "素材路径必须是绝对路径")
        path = path.resolve()
        if not path.is_file():
            raise AppError(ErrorCode.VALIDATION_ERROR, f"素材文件不存在：{path.name}")
        exts = cls._VIDEO_EXTS if kind == "video" else cls._IMAGE_EXTS
        if path.suffix.lower() not in exts:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"不支持的素材格式：{path.suffix or '无扩展名'}")
        size = path.stat().st_size
        limit = cls._MAX_VIDEO_BYTES if kind == "video" else cls._MAX_IMAGE_BYTES
        if size == 0 or size > limit:
            raise AppError(ErrorCode.VALIDATION_ERROR, "素材文件为空或超过大小限制")
        return str(path), size

    @staticmethod
    def _numeric_id(raw: str, label: str) -> str:
        value = str(raw).strip()
        if not value.isdigit():
            raise AppError(ErrorCode.VALIDATION_ERROR, f"{label}必须是数字")
        return value

    @staticmethod
    def _find_id(data: Any, keys: tuple[str, ...]) -> str:
        """递归查找 CLI 返回的媒体 / 图片 ID；字段名大小写与嵌套层级不固定。"""
        if isinstance(data, dict):
            for key, value in data.items():
                if any(key.lower() == candidate.lower() for candidate in keys):
                    if isinstance(value, (str, int)) and not isinstance(value, bool) and str(value).strip():
                        return str(value).strip()
            for value in data.values():
                found = DouyinCliService._find_id(value, keys)
                if found:
                    return found
        elif isinstance(data, list):
            for item in data:
                found = DouyinCliService._find_id(item, keys)
                if found:
                    return found
        return ""

    def _require_command(self, group: str, sub: str, label: str) -> None:
        """执行写命令前确认本机 CLI 真的支持，避免版本回退后误调用。"""
        caps = self.capabilities()
        if sub not in caps.get("commands", {}).get(group, []):
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                f"当前抖音CLI（{caps.get('version', 'unknown')}）不支持{label}，请检查安装版本",
            )

    def _run_write(self, args: list[str], confirm: bool, timeout: int = 300) -> dict[str, Any]:
        flags = [*args, "--yes" if confirm else "--dry-run"]
        return self._stringify_large_ints(self._ok_data(self._run(*flags, timeout=timeout)))

    def video_upload(self, file: str, confirm: bool = False) -> dict[str, Any]:
        """上传本地视频换取投稿用的加密媒体 ID。"""
        self._require_command("video", "upload", "视频上传")
        path, size = self._local_file(file, "video")
        data = self._run_write(["video", "upload", "--file", path], confirm, timeout=600)
        data["_preview"] = {"file": path, "size_bytes": size, "confirmed": confirm}
        return data

    def video_publish(
        self,
        *,
        file: str | None,
        video_id: str | None,
        title: str,
        cover_image: str | None = None,
        cover_tsp: float | None = None,
        private_status: int = 0,
        download_type: int | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """投稿发布。预览模式不写远端；确认模式逐步上传并在每步失败时停下。"""
        self._require_command("video", "publish", "投稿发布")
        clean_title = title.strip()
        if not clean_title:
            raise AppError(ErrorCode.VALIDATION_ERROR, "投稿标题不能为空")
        if not file and not video_id:
            raise AppError(ErrorCode.VALIDATION_ERROR, "请选择本地视频或填写已上传的媒体 ID")
        video_path = self._local_file(file, "video")[0] if file else ""
        cover_path = self._local_file(cover_image, "image")[0] if cover_image else ""
        if cover_path and cover_tsp is not None:
            raise AppError(ErrorCode.VALIDATION_ERROR, "自定义封面图片与封面时间点只能选一个")

        preview: dict[str, Any] = {
            "file": video_path or None,
            "video_id": str(video_id).strip() if video_id else None,
            "title": clean_title,
            "cover_image": cover_path or None,
            "cover_tsp": cover_tsp,
            "private_status": private_status,
            "download_type": download_type,
            "confirmed": confirm,
        }
        if not confirm:
            args = ["video", "publish", "--dry-run"]
            if video_path:
                args += ["--file", video_path]
            else:
                args += ["--video-id", preview["video_id"]]
            args += ["--title", clean_title]
            data = self._ok_data(self._run(*args, timeout=60))
            data["_preview"] = preview
            return data

        # 上传视频与封面都是独立写操作；任一步结果不确定就停止，不自动重试。
        media_id = str(video_id).strip() if video_id else ""
        if not media_id:
            upload = self._ok_data(self._run("video", "upload", "--file", video_path, "--yes", timeout=600))
            media_id = self._find_id(upload, ("video_id", "VideoId", "media_id", "MediaId"))
            if not media_id:
                return {
                    "ok": False, "stage": "upload", "_preview": preview,
                    "message": "视频已上传但未返回媒体 ID，请先核对作品列表，不要重复投稿", "data": upload,
                }

        payload: dict[str, Any] = {
            "video_id": media_id,
            "text": clean_title,
            "private_status": private_status,
        }
        if cover_path:
            cover = self._ok_data(self._run("video", "upload-image", "--file", cover_path, "--yes", timeout=300))
            image_id = self._find_id(cover, ("image_id", "ImageId"))
            if not image_id:
                return {
                    "ok": False, "stage": "cover", "_preview": preview,
                    "message": "封面已上传但未返回 image_id，请核对后再投稿", "data": cover,
                }
            payload["custom_cover_image_url"] = image_id
        if cover_tsp is not None:
            payload["cover_tsp"] = cover_tsp
        if download_type is not None:
            payload["download_type"] = download_type

        data = self._ok_data(self._run(
            "video", "publish", "--data", json.dumps(payload, ensure_ascii=False), "--yes", timeout=300,
        ))
        data["_preview"] = preview
        return self._stringify_large_ints(data)

    def comment_list(
        self,
        video_id: str,
        comment_id: str | None = None,
        page_size: int = 20,
        page_token: str = "0",
    ) -> dict[str, Any]:
        """查询作品评论；传 comment_id 时查询该评论的回复。"""
        sub = "reply-list" if comment_id else "list"
        self._require_command("comment", sub, "评论查询")
        args = [
            "comment", sub,
            "--video-id", self._numeric_id(video_id, "作品 ID"),
            "--page-size", str(page_size),
            "--page-token", str(page_token),
        ]
        if comment_id:
            args += ["--comment-id", self._numeric_id(comment_id, "评论 ID")]
        return self._stringify_large_ints(self._ok_data(self._run(*args, timeout=180)))

    def comment_write(
        self,
        *,
        video_id: str,
        text: str,
        comment_id: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """发表一级评论或回复已有评论；预览不发送，确认后才传 --yes。"""
        sub = "reply" if comment_id else "create"
        self._require_command("comment", sub, "评论回复" if comment_id else "发表评论")
        clean = text.strip()
        if not clean:
            raise AppError(ErrorCode.VALIDATION_ERROR, "评论内容不能为空")
        vid = self._numeric_id(video_id, "作品 ID")
        args = ["comment", sub, "--video-id", vid, "--text", clean]
        if comment_id:
            args += ["--comment-id", self._numeric_id(comment_id, "评论 ID")]
        data = self._run_write(args, confirm, timeout=180)
        data["_preview"] = {
            "video_id": vid, "comment_id": comment_id, "text": clean, "confirmed": confirm,
        }
        return data
