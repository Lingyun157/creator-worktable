"""创作工具服务：可用性探测 + 任务提交 + 同步时长统计（PRD 3.3）。"""

from __future__ import annotations

import importlib.util
import logging
import time
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import ErrorCode, MediaType, TaskType
from app.core.errors import AppError, material_not_found, validation_error
from app.db.models import Material
from app.services import media as media_service
from app.services.anime_denoise_service import AnimeDenoiseService
from app.services.douyin_cli_service import DouyinCliService
from app.services.material_service import MaterialService
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

logger = logging.getLogger(__name__)

#: 模型源可达性缓存 {host: (时间戳, 是否可达)}，避免每次提交都做 TCP 探测
_MODEL_SOURCE_CACHE: dict[str, tuple[float, bool]] = {}


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


class ToolService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)
        self.materials = MaterialService(db)
        self.tasks = TaskService(db)

    # ------------------------------------------------------------------
    # 工具清单与依赖探测
    # ------------------------------------------------------------------

    def _deps(self) -> dict[str, bool]:
        ffmpeg_path = self.settings.ffmpeg_path()
        return {
            "ffmpeg": media_service.ffmpeg_available(ffmpeg_path),
            "ffprobe": media_service.ffprobe_path(ffmpeg_path) is not None,
            "Pillow": _has_module("PIL"),
            "faster-whisper": _has_module("faster_whisper"),
            "anime_denoise": AnimeDenoiseService(self.db).resolve() is not None,
            "douyin_cli": DouyinCliService(self.db).available(),
        }

    def list_tools(self) -> dict[str, Any]:
        deps = self._deps()
        definitions = [
            {
                "key": "convert",
                "name": "格式转换",
                "description": "视频转 MP4、音频转 MP3，支持批量转换",
                "icon": "swap",
                "group": "media",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/convert",
            },
            {
                "key": "trim",
                "name": "片段截取",
                "description": "精准截取视频/音频片段，自定义起止时间",
                "icon": "scissors",
                "group": "media",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/trim",
            },
            {
                "key": "extract_audio",
                "name": "音视频分离",
                "description": "一键提取视频原声，分离画面与音频",
                "icon": "headset",
                "group": "media",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/extract-audio",
            },
            {
                "key": "compress",
                "name": "画质压缩",
                "description": "无损压缩视频体积，适配平台上传规格",
                "icon": "compress",
                "group": "media",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/compress",
            },
            {
                "key": "duration",
                "name": "时长统计",
                "description": "批量统计素材时长，方便剪辑排版",
                "icon": "clock",
                "group": "efficiency",
                "requires": ["ffprobe"],
                "endpoint": "/api/v1/tools/duration",
            },
            {
                "key": "subtitle",
                "name": "字幕提取",
                "description": "一键识别视频原声，生成文字字幕（简体中文）",
                "icon": "text",
                "group": "efficiency",
                "requires": ["ffmpeg", "faster-whisper"],
                "endpoint": "/api/v1/tools/subtitle",
            },
            {
                "key": "crop_cover",
                "name": "封面裁剪",
                "description": "自定义尺寸裁剪封面图，适配 B站、抖音平台比例",
                "icon": "crop",
                "group": "efficiency",
                "requires": ["Pillow"],
                "endpoint": "/api/v1/tools/crop-cover",
            },
            {
                "key": "upscale",
                "name": "视频超分",
                "description": "提升视频分辨率（2~4 倍或指定 1080P/4K），改善素材清晰度",
                "icon": "zoom-in",
                "group": "enhance",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/upscale",
            },
            {
                "key": "interpolate",
                "name": "视频补帧",
                "description": "运动补偿插帧，把 30fps 素材提升到 60/120fps，让慢动作更顺滑",
                "icon": "film",
                "group": "enhance",
                "requires": ["ffmpeg"],
                "endpoint": "/api/v1/tools/interpolate",
            },
            {
                "key": "anime_denoise",
                "name": "GPT 图去噪",
                "description": "去除 GPT 生图在二次元画面上的鱼鳞纹与碎片化噪点，保留原有画风",
                "icon": "sparkles",
                "group": "enhance",
                "requires": ["anime_denoise"],
                "endpoint": "/api/v1/tools/anime-denoise",
            },
            {
                "key": "douyin_cli",
                "name": "抖音CLI · 账号与作品",
                "description": "扫码授权后查询自己的作品、口播文案与收藏，数据来自抖音开放平台官方接口",
                "icon": "video",
                "group": "efficiency",
                "requires": ["douyin_cli"],
                "endpoint": "/api/v1/douyin",
            },
            {
                "key": "frame_studio",
                "name": "帧工坊 · 逐帧编辑",
                "description": "拖入视频即拆成帧序列，可替换 / 插入 / ×2 补帧后重新合成 MP4、GIF 或导出帧包",
                "icon": "frames",
                "group": "frame",
                "requires": ["ffmpeg", "ffprobe"],
                "endpoint": "/api/v1/frames",
            },
        ]

        tools = []
        for item in definitions:
            missing = [dep for dep in item["requires"] if not deps.get(dep)]
            tools.append(
                {
                    "key": item["key"],
                    "name": item["name"],
                    "description": item["description"],
                    "icon": item["icon"],
                    "group": item["group"],
                    "available": not missing,
                    "requires": item["requires"],
                    "missing_deps": missing,
                    "endpoint": item["endpoint"],
                }
            )
        return {
            "ffmpeg_available": deps["ffmpeg"],
            "tools": tools,
            "enhance_engines": self._enhance_engines(),
        }

    def _enhance_engines(self) -> dict[str, Any]:
        """超分 / 补帧的引擎可用性（AI 外部程序是否已配置）。"""
        from app.services.enhance_service import EnhanceService

        try:
            status = EnhanceService(self.db).engine_status()
        except Exception:  # noqa: BLE001 - 探测失败不影响工具清单
            logger.warning("画质增强引擎探测失败", exc_info=True)
            return {"ffmpeg": False, "upscale_ai": False, "interpolate_ai": False}
        return status

    def _require(self, *deps: str) -> None:
        available = self._deps()
        missing = [d for d in deps if not available.get(d)]
        if missing:
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                f"该工具不可用：缺少 {'、'.join(missing)}，请在「设置」中配置路径",
            )

    def _load_materials(self, ids: list[int]) -> list[Material]:
        rows = list(self.db.scalars(select(Material).where(Material.id.in_(ids))).all())
        if not rows:
            raise material_not_found("指定的素材不存在")
        missing = set(ids) - {m.id for m in rows}
        if missing:
            logger.warning("部分素材不存在：%s", missing)
        for m in rows:
            if not Path(m.file_path).exists():
                raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{m.title}")
        return rows

    # ------------------------------------------------------------------
    # 提交任务
    # ------------------------------------------------------------------

    def _submit_batch(
        self,
        *,
        type_: str,
        ids: list[int],
        params: dict[str, Any],
        title_prefix: str,
    ) -> dict[str, Any]:
        rows = self._load_materials(ids)
        task_ids: list[str] = []
        position = 0
        for material in rows:
            task = self.tasks.create_task(
                type_=type_,
                title=f"{title_prefix}：{material.title}",
                params={**params, "material_ids": [material.id]},
                material_id=material.id,
                max_retries=1,
            )
            if not position:
                position = self.tasks.queue_position(task)
            self.tasks.enqueue(task)
            task_ids.append(task.id)
        self.db.commit()
        return {"task_ids": task_ids, "total": len(task_ids), "queue_position": position}

    def submit_convert(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require("ffmpeg")
        return self._submit_batch(
            type_=TaskType.CONVERT,
            ids=[int(i) for i in payload["material_ids"]],
            params={k: v for k, v in payload.items() if k != "material_ids"},
            title_prefix="格式转换",
        )

    def submit_extract_audio(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require("ffmpeg")
        return self._submit_batch(
            type_=TaskType.EXTRACT_AUDIO,
            ids=[int(i) for i in payload["material_ids"]],
            params={k: v for k, v in payload.items() if k != "material_ids"},
            title_prefix="音视频分离",
        )

    def submit_compress(self, payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("mode") == "target_size" and not payload.get("target_size_mb"):
            raise validation_error("mode=target_size 时必须提供 target_size_mb")
        self._require("ffmpeg")
        return self._submit_batch(
            type_=TaskType.COMPRESS,
            ids=[int(i) for i in payload["material_ids"]],
            params={k: v for k, v in payload.items() if k != "material_ids"},
            title_prefix="画质压缩",
        )

    def submit_trim(self, payload: dict[str, Any]) -> dict[str, Any]:
        # 先做语义校验，再检查依赖，保证错误提示更贴近用户意图
        material = self.materials.get(int(payload["material_id"]))
        if not Path(material.file_path).exists():
            raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{material.title}")

        start = float(payload["start"])
        end = float(payload["end"])
        if end <= start:
            raise AppError(ErrorCode.INVALID_TIME_RANGE, f"截取区间无效：end（{end}）必须大于 start（{start}）")
        if material.duration and end > material.duration + 0.5:
            raise AppError(
                ErrorCode.INVALID_TIME_RANGE,
                f"截取区间无效：end（{end}）超出素材时长（{material.duration:.1f}s）",
            )
        self._require("ffmpeg")

        task = self.tasks.create_task(
            type_=TaskType.TRIM,
            title=f"片段截取：{material.title}",
            params=payload,
            material_id=material.id,
            max_retries=1,
        )
        position = self.tasks.queue_position(task)
        self.tasks.enqueue(task)
        self.db.commit()
        return {
            "task_ids": [task.id],
            "total": 1,
            "queue_position": position,
            "expected_duration": round(end - start, 3),
        }

    def submit_subtitle(self, payload: dict[str, Any]) -> dict[str, Any]:
        self._require("ffmpeg", "faster-whisper")
        material = self.materials.get(int(payload["material_id"]))
        if not Path(material.file_path).exists():
            raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{material.title}")

        model = payload.get("model") or self.settings.get("tools.subtitle_model") or "base"
        ready, detail = self.subtitle_model_state(str(model))
        if not ready:
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                f"语音识别模型「{model}」尚未就绪（{detail}）。"
                "请在「设置 → 创作工具」配置本地模型目录（tools.subtitle_model_dir），"
                "或确认可访问模型源后重试。为避免长时间无响应，服务端不会在后台静默等待下载。",
            )

        task = self.tasks.create_task(
            type_=TaskType.SUBTITLE,
            title=f"字幕提取：{material.title}",
            params={**payload, "model": model},
            material_id=material.id,
            max_retries=0,
        )
        position = self.tasks.queue_position(task)
        self.tasks.enqueue(task)
        self.db.commit()

        speed = {"tiny": 8, "base": 15, "small": 30, "medium": 60}.get(str(model), 15)
        estimate = int((material.duration or 0) / max(speed, 1)) + 5
        return {
            "task_ids": [task.id],
            "total": 1,
            "queue_position": position,
            "model": model,
            "estimated_seconds": estimate,
        }

    # ------------------------------------------------------------------
    # 语音识别模型就绪度
    # ------------------------------------------------------------------

    def subtitle_model_state(self, model: str) -> tuple[bool, str]:
        """判断 Whisper 模型能否**立即**使用（不发起长时间网络请求）。

        优先顺序：
        1. 设置中配置的本地模型目录（完全离线）；
        2. 已下载到缓存目录的模型；
        3. 允许下载且模型源可达 → 视为可用（首次使用会下载，耗时取决于网络）。

        之所以要预检：模型源不可达时 `WhisperModel()` 会长时间重试（实测把一次
        字幕任务挂到 40 分钟以上），必须提前以 50001 快速失败并给出可操作建议。
        """
        from app.core.config import config

        configured = self.settings.get("tools.subtitle_model_dir")
        if configured:
            path = Path(str(configured))
            if path.is_dir():
                return True, "使用本地模型目录"
            return False, f"配置的本地模型目录不存在：{configured}"

        if self._model_in_cache(model):
            return True, "模型已缓存"

        if not config.allow_model_download:
            return False, "当前环境未开启模型下载"

        if self._model_source_reachable():
            return True, "将首次下载模型"
        return False, "模型源不可达，且本地无缓存"

    def _model_in_cache(self, model: str) -> bool:
        """检查模型是否已完整下载到缓存目录。"""
        from app.core.config import config

        roots = [config.cache_path / "whisper"]
        configured = self.settings.get("tools.subtitle_model_dir")
        if configured:
            roots.append(Path(str(configured)))
        # faster-whisper 也接受直接指向模型目录的路径
        needle = model.replace("/", "--")
        for root in roots:
            if not root.is_dir():
                continue
            for repo in (root / f"models--Systran--faster-whisper-{needle}", root / needle):
                snapshots = repo / "snapshots"
                if snapshots.is_dir():
                    for snapshot in snapshots.iterdir():
                        if (snapshot / "model.bin").exists() or (snapshot / "model.safetensors").exists():
                            return True
                if (repo / "model.bin").exists():
                    return True
        return False

    def _model_source_reachable(self) -> bool:
        """快速探测模型源（默认国内镜像）是否可达，结果缓存 60 秒。"""
        import socket
        from urllib.parse import urlparse

        from app.core.config import config

        endpoint = self.settings.get("tools.hf_endpoint") or config.hf_endpoint or "https://huggingface.co"
        host = urlparse(endpoint if "://" in endpoint else f"https://{endpoint}").hostname
        if not host:
            return False

        now = time.time()
        cached = _MODEL_SOURCE_CACHE.get(host)
        if cached and now - cached[0] < 60:
            return cached[1]

        try:
            sock = socket.create_connection((host, 443), timeout=3)
            sock.close()
            reachable = True
        except OSError:
            reachable = False
        _MODEL_SOURCE_CACHE[host] = (now, reachable)
        return reachable

    def submit_crop_cover(self, payload: dict[str, Any]) -> dict[str, Any]:
        material_id = payload.get("material_id")
        image_path = payload.get("image_path")
        if not material_id and not image_path:
            raise validation_error("material_id 与 image_path 至少提供一个")

        if material_id:
            material = self.materials.get(int(material_id))
            if material.media_type == MediaType.VIDEO:
                self._require("ffmpeg", "Pillow")
            else:
                self._require("Pillow")
        else:
            self._require("Pillow")
            if not Path(str(image_path)).exists():
                raise AppError(ErrorCode.INVALID_PATH, f"图片不存在：{image_path}")

        task = self.tasks.create_task(
            type_=TaskType.CROP_COVER,
            title="封面裁剪",
            params=payload,
            material_id=int(material_id) if material_id else None,
            max_retries=1,
        )
        position = self.tasks.queue_position(task)
        self.tasks.enqueue(task)
        self.db.commit()
        return {"task_ids": [task.id], "total": 1, "queue_position": position}

    # ------------------------------------------------------------------
    # 同步：批量时长统计
    # ------------------------------------------------------------------

    def duration(self, payload: dict[str, Any]) -> dict[str, Any]:
        ids = [int(i) for i in payload["material_ids"]]
        refresh = bool(payload.get("refresh"))
        rows = list(self.db.scalars(select(Material).where(Material.id.in_(ids))).all())
        found = {m.id: m for m in rows}

        items: list[dict[str, Any]] = []
        total_duration = 0.0
        total_size = 0
        for mid in ids:
            material = found.get(mid)
            if material is None:
                items.append(
                    {
                        "material_id": mid,
                        "title": "",
                        "duration": None,
                        "size": 0,
                        "resolution": None,
                        "media_type": "",
                        "ok": False,
                        "error": "素材不存在",
                    }
                )
                continue

            duration = material.duration
            width, height = material.width, material.height
            if refresh and Path(material.file_path).exists():
                info = media_service.probe(material.file_path, self.settings.ffmpeg_path())
                if info:
                    duration = info.get("duration") or duration
                    width = info.get("width") or width
                    height = info.get("height") or height
                    material.duration = duration
                    material.width = width
                    material.height = height

            resolution = f"{width}x{height}" if width and height else None
            ok = not (duration is None and material.media_type == MediaType.VIDEO and refresh)
            items.append(
                {
                    "material_id": material.id,
                    "title": material.title,
                    "duration": duration,
                    "size": material.file_size,
                    "resolution": resolution,
                    "media_type": material.media_type,
                    "ok": ok,
                    "error": None if ok else "无法读取时长（缺少 ffprobe？）",
                }
            )
            total_duration += duration or 0
            total_size += material.file_size

        if refresh:
            self.db.commit()

        return {
            "total_duration": round(total_duration, 3),
            "total_size": total_size,
            "items": items,
        }

    # ------------------------------------------------------------------
    # 产出查询
    # ------------------------------------------------------------------

    def task_output(self, task_id: str) -> dict[str, Any]:
        task = self.tasks.get(task_id)
        from app.services.task_service import loads

        result = loads(task.result, {}) or {}
        return {
            "task_id": task.id,
            "output_paths": result.get("output_paths") or [],
            "material_ids": result.get("material_ids") or [],
            "file_size": int(result.get("file_size") or 0),
        }
