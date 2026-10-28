"""画质增强服务：视频超分辨率与补帧（PRD 3.3 扩展）。

设计要点
--------
1. **双引擎**：
   - `ffmpeg`（内置，零依赖）：超分用 `scale=...:flags=lanczos`（可选 `unsharp` 锐化），
     补帧用 `minterpolate` 运动补偿插帧；
   - `ai`（外部程序，可选）：若用户在设置中配置了 `tools.upscale_bin` /
     `tools.interpolate_bin`，则按命令模板调用外部 AI 程序（如 Real-ESRGAN / RIFE
     的 ncnn-vulkan 版本），画质更好。
2. **不做静默联网**：程序不会自动下载任何模型或二进制；未配置外部程序时
   `engine=auto` 自动降级到 ffmpeg，`engine=ai` 则报 50001 并给出配置提示。
3. 真正的编解码在 `app/tasks/jobs.py` 的 `handle_upscale` / `handle_interpolate` 中执行，
   本模块只负责「可用性探测 + 参数校验 + 创建任务」。
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import EnhanceEngine, ErrorCode, MediaType, TaskType
from app.core.errors import AppError, material_not_found, validation_error
from app.db.models import Material
from app.services import media as media_service
from app.services.material_service import MaterialService
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

# 目标分辨率预设（宽 x 高）
RESOLUTION_PRESETS: dict[str, tuple[int, int]] = {
    "480p": (854, 480),
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "2k": (2560, 1440),
    "1440p": (2560, 1440),
    "4k": (3840, 2160),
    "2160p": (3840, 2160),
}

# AI 引擎常用的模型档位名（外部程序自行解释）
MODEL_CHOICES = ("fast", "balanced", "quality")


class EnhanceService:
    """超分 / 补帧任务提交。"""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)
        self.materials = MaterialService(db)
        self.tasks = TaskService(db)

    # ------------------------------------------------------------------
    # 引擎探测
    # ------------------------------------------------------------------

    def _bin_for(self, kind: str) -> str | None:
        """返回用户配置的外部 AI 程序路径（不存在则 None）。"""
        key = "tools.upscale_bin" if kind == "upscale" else "tools.interpolate_bin"
        raw = self.settings.get(key)
        if not raw:
            return None
        path = Path(str(raw)).expanduser()
        if path.is_file():
            return str(path)
        # 允许只写命令名，交给 PATH 查找
        found = shutil.which(str(raw))
        return found

    def _ffmpeg_ok(self) -> bool:
        return media_service.ffmpeg_available(self.settings.ffmpeg_path())

    def engine_status(self) -> dict[str, Any]:
        """两个工具各自的引擎可用性（供 GET /tools 展示）。"""
        return {
            "ffmpeg": self._ffmpeg_ok(),
            "upscale_ai": self._bin_for("upscale") is not None,
            "interpolate_ai": self._bin_for("interpolate") is not None,
        }

    def _resolve_engine(self, kind: str, requested: str) -> str:
        """确定实际使用的引擎，必要时抛 50001。"""
        ai_bin = self._bin_for(kind)
        if requested == EnhanceEngine.AI:
            if not ai_bin:
                raise AppError(
                    ErrorCode.TOOL_UNAVAILABLE,
                    f"未配置{'超分' if kind == 'upscale' else '补帧'} AI 程序："
                    f"请在「设置 → 创作工具」中填写外部程序路径（如 realesrgan-ncnn-vulkan）",
                )
            return EnhanceEngine.AI
        if requested == EnhanceEngine.FFMPEG:
            if not self._ffmpeg_ok():
                raise AppError(ErrorCode.TOOL_UNAVAILABLE, "该工具不可用：缺少 ffmpeg，请在「设置」中配置路径")
            return EnhanceEngine.FFMPEG
        # auto：优先 AI，其次 ffmpeg
        if ai_bin:
            return EnhanceEngine.AI
        if not self._ffmpeg_ok():
            raise AppError(ErrorCode.TOOL_UNAVAILABLE, "该工具不可用：缺少 ffmpeg，请在「设置」中配置路径")
        return EnhanceEngine.FFMPEG

    # ------------------------------------------------------------------
    # 参数校验
    # ------------------------------------------------------------------

    def _load_materials(self, ids: list[int], *, kind: str) -> list[Material]:
        rows = list(self.db.scalars(select(Material).where(Material.id.in_(ids))).all())
        if not rows:
            raise material_not_found("指定的素材不存在")
        for m in rows:
            if not Path(m.file_path).exists():
                raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{m.title}")
            if m.media_type != MediaType.VIDEO:
                raise validation_error(f"「{kind}」仅支持视频素材：{m.title} 是 {m.media_type}")
        return rows

    @staticmethod
    def resolve_target_size(material: Material, payload: dict[str, Any]) -> tuple[int | None, int | None]:
        """把 target_resolution / scale 解析为具体的输出宽高。"""
        preset = payload.get("target_resolution")
        if preset:
            size = RESOLUTION_PRESETS.get(str(preset).lower())
            if size is None:
                allowed = "、".join(sorted(set(RESOLUTION_PRESETS)))
                raise validation_error(f"不支持的目标分辨率：{preset}，可选：{allowed}")
            return size
        return None, None

    def _resolve_target_fps(self, material: Material, payload: dict[str, Any], engine: str) -> float:
        """把 multiplier / target_fps 解析为具体目标帧率。"""
        if payload.get("mode") == "target_fps":
            fps = float(payload["target_fps"])
        else:
            multiplier = float(payload.get("multiplier") or 2.0)
            info = media_service.probe(material.file_path, self.settings.ffmpeg_path()) if engine == EnhanceEngine.FFMPEG else {}
            source_fps = float(payload.get("source_fps") or 0) or float(info.get("fps") or 0)
            if source_fps <= 0:
                source_fps = 30.0  # 探测失败时的保守假设，任务执行阶段会再次探测并纠正
            fps = source_fps * multiplier
        if fps <= 0 or fps > 480:
            raise validation_error(f"目标帧率超出范围（1~480）：{fps}")
        return round(fps, 3)

    # ------------------------------------------------------------------
    # 提交
    # ------------------------------------------------------------------

    def submit_upscale(self, payload: dict[str, Any]) -> dict[str, Any]:
        """提交超分任务（API.md 13.10）。"""
        ids = [int(i) for i in payload["material_ids"]]
        engine = self._resolve_engine("upscale", str(payload.get("engine") or EnhanceEngine.AUTO))
        rows = self._load_materials(ids, kind="视频超分辨率")

        task_ids: list[str] = []
        position = 0
        for material in rows:
            width, height = self.resolve_target_size(material, payload)
            params = {
                **payload,
                "material_ids": [material.id],
                "engine": engine,
                "model": str(payload.get("model") or self.settings.get("tools.enhance_model") or "balanced"),
                "target_width": width,
                "target_height": height,
                "source_width": material.width,
                "source_height": material.height,
            }
            task = self.tasks.create_task(
                type_=TaskType.UPSCALE,
                title=f"视频超分：{material.title}",
                params=params,
                material_id=material.id,
                max_retries=1,
            )
            if not position:
                position = self.tasks.queue_position(task)
            self.tasks.enqueue(task)
            task_ids.append(task.id)

        self.db.commit()
        target = f"{width}x{height}" if width and height else f"{payload.get('scale') or 2}x"
        return {
            "task_ids": task_ids,
            "total": len(task_ids),
            "queue_position": position,
            "engine": engine,
            "model": str(payload.get("model") or self.settings.get("tools.enhance_model") or "balanced"),
            "estimated_seconds": self._estimate_seconds(rows, factor=3.0),
            "expected_duration": target,
        }

    def submit_interpolate(self, payload: dict[str, Any]) -> dict[str, Any]:
        """提交补帧任务（API.md 13.11）。"""
        ids = [int(i) for i in payload["material_ids"]]
        engine = self._resolve_engine("interpolate", str(payload.get("engine") or EnhanceEngine.AUTO))
        rows = self._load_materials(ids, kind="视频补帧")

        task_ids: list[str] = []
        position = 0
        for material in rows:
            target_fps = self._resolve_target_fps(material, payload, engine)
            params = {
                **payload,
                "material_ids": [material.id],
                "engine": engine,
                "model": str(payload.get("model") or self.settings.get("tools.enhance_model") or "balanced"),
                "target_fps": target_fps,
            }
            task = self.tasks.create_task(
                type_=TaskType.INTERPOLATE,
                title=f"视频补帧：{material.title}",
                params=params,
                material_id=material.id,
                max_retries=1,
            )
            if not position:
                position = self.tasks.queue_position(task)
            self.tasks.enqueue(task)
            task_ids.append(task.id)

        self.db.commit()
        return {
            "task_ids": task_ids,
            "total": len(task_ids),
            "queue_position": position,
            "engine": engine,
            "model": str(payload.get("model") or self.settings.get("tools.enhance_model") or "balanced"),
            "estimated_seconds": self._estimate_seconds(rows, factor=self._interpolate_factor(payload)),
        }

    @staticmethod
    def _interpolate_factor(payload: dict[str, Any]) -> float:
        """补帧耗时系数（相对素材时长的倍数），按实测标定。

        实测 1080P30→60、2 秒素材：
        - mci + aobmc + bidir + vsbmc=1 → 39.3s ≈ 20x
        - mci + obmc + bilat + vsbmc=0 + search_param=16 → 19.4s ≈ 10x
        - blend ≈ 1x，dup（fps 滤镜）≈ 1x

        旧实现固定用 2.0，把 20 分钟的活估算成 2 分钟，用户只能干等。
        """
        mi_mode = str(payload.get("mi_mode") or "mci")
        if mi_mode in {"dup", "blend"}:
            return 2.0
        heavy = bool(payload.get("vsbmc")) or str(payload.get("mc_mode") or "obmc") == "aobmc"
        return 20.0 if heavy else 10.0

    @staticmethod
    def _estimate_seconds(rows: list[Material], *, factor: float) -> int:
        """粗略估算耗时：素材总时长 × 系数 + 固定开销。"""
        total = sum(float(m.duration or 0) for m in rows)
        return int(total * factor) + 5

    # ------------------------------------------------------------------
    # 外部 AI 命令拼接（由任务执行器调用）
    # ------------------------------------------------------------------

    def build_ai_command(
        self,
        kind: str,
        src: Path,
        dst: Path,
        *,
        scale: float = 2.0,
        model: str = "balanced",
    ) -> list[str]:
        """按命令模板生成外部 AI 程序的调用参数。"""
        binary = self._bin_for(kind)
        if not binary:
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                f"未配置{'超分' if kind == 'upscale' else '补帧'} AI 程序，请先在「设置 → 创作工具」中配置",
            )
        key = "tools.upscale_args" if kind == "upscale" else "tools.interpolate_args"
        template = str(self.settings.get(key) or "").strip()
        if not template:
            raise AppError(ErrorCode.TOOL_UNAVAILABLE, "外部 AI 程序参数模板为空，请在「设置」中补充")

        values = {
            "input": str(src),
            "output": str(dst),
            "scale": str(int(scale) if float(scale).is_integer() else scale),
            "model": str(model),
        }
        try:
            args = [part.format(**values) for part in template.split()]
        except KeyError as exc:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"命令模板占位符不支持：{exc}") from exc
        return [binary, *args]
