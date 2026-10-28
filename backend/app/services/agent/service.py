"""Agent 服务门面：能力探测 + 任务提交。

API 层只跟这里打交道，不直接碰模型客户端。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import ErrorCode, MediaType, TaskType
from app.core.errors import AppError
from app.db.models import Material
from app.services.agent.remotion import RemotionRenderer
from app.services.agent.settings import LLM_PRESETS, IMAGE_PRESETS, AgentSettings
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

logger = logging.getLogger(__name__)

ASPECTS = ("16:9", "9:16", "1:1", "4:3")


class AgentService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)
        self.agent_settings = AgentSettings(self.settings)
        self.tasks = TaskService(db)

    # ---------- 能力探测 ----------

    def capabilities(self) -> dict[str, Any]:
        """返回前端需要的全部状态：模型是否配好、渲染环境是否就绪。"""
        llm_keys = {
            "provider": self.settings.get("agent.llm_provider"),
            "model": self.settings.get("agent.llm_model"),
            "base_url": self.settings.get("agent.llm_base_url"),
            "configured": bool(self.settings.get("agent.llm_api_key")),
        }
        image_keys = {
            "provider": self.settings.get("agent.image_provider"),
            "model": self.settings.get("agent.image_model"),
            "base_url": self.settings.get("agent.image_base_url"),
            "configured": bool(self.settings.get("agent.image_api_key"))
            or bool(self.settings.get("agent.image_reuse_llm_key") and self.settings.get("agent.llm_api_key")),
        }
        try:
            render = RemotionRenderer(self.agent_settings).status()
        except Exception as exc:  # noqa: BLE001 - 探测失败不该阻塞页面
            logger.warning("渲染环境探测失败：%s", exc)
            render = {"ready": False, "error": str(exc)}

        return {
            "llm": {
                **llm_keys,
                "provider_presets": sorted(LLM_PRESETS),
            },
            "image": {
                **image_keys,
                "provider_presets": sorted(IMAGE_PRESETS),
            },
            "render": render,
            "aspects": list(ASPECTS),
            "ready": bool(llm_keys["configured"] and render.get("ready")),
        }

    # ---------- 提交 ----------

    def submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        prompt = str(payload.get("prompt") or "").strip()
        if not prompt:
            raise AppError(ErrorCode.VALIDATION_ERROR, "请填写创作需求")

        aspect = str(payload.get("aspect") or "16:9")
        if aspect not in ASPECTS:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"画幅只能是 {'、'.join(ASPECTS)}")

        duration = float(payload.get("duration") or 30)
        if not (5 <= duration <= 300):
            raise AppError(ErrorCode.VALIDATION_ERROR, "成片时长需在 5~300 秒之间")

        # 配置不全时提前失败，避免任务跑一半才报错
        self.agent_settings.llm()
        with_images = bool(payload.get("with_images", True))
        if with_images:
            try:
                self.agent_settings.image()
            except AppError as exc:
                logger.warning("图片模型不可用，降级为纯文字排版：%s", exc.message)
                with_images = False

        params = {
            "prompt": prompt,
            "duration": duration,
            "aspect": aspect,
            "style": str(payload.get("style") or "").strip() or None,
            "with_images": with_images,
            "add_to_library": bool(payload.get("add_to_library", True)),
            "title": str(payload.get("title") or "").strip() or None,
        }

        title = params["title"] or (prompt[:18] + ("…" if len(prompt) > 18 else ""))
        task = self.tasks.create_task(
            type_=TaskType.AGENT_VIDEO,
            title=f"AI 成片：{title}",
            params=params,
            max_retries=0,
        )
        position = self.tasks.queue_position(task)
        self.tasks.enqueue(task)
        self.db.commit()

        return {
            "task_ids": [task.id],
            "total": 1,
            "queue_position": position,
            "with_images": with_images,
            "estimated_seconds": int(duration * 6 + 90),
            "aspect": aspect,
            "duration": duration,
        }

    # ---------- 素材剪辑 ----------

    def submit_edit(self, payload: dict[str, Any]) -> dict[str, Any]:
        """用用户自己的素材剪一条片子。

        与 `submit` 的区别在于：不碰图片模型、不生成任何画面。素材已经是
        用户拍好的，模型只负责「哪段配哪句、切几秒、用什么转场」。
        """
        raw_ids = payload.get("material_ids") or []
        try:
            ids = [int(x) for x in raw_ids]
        except (TypeError, ValueError):
            raise AppError(ErrorCode.VALIDATION_ERROR, "素材 ID 格式不正确") from None
        if not ids:
            raise AppError(ErrorCode.VALIDATION_ERROR, "请先选择要剪辑的素材")

        # 去重但保留用户选定的顺序——那个顺序本身就是一条剪辑建议
        seen: set[int] = set()
        ids = [i for i in ids if not (i in seen or seen.add(i))]

        rows = self.db.scalars(select(Material).where(Material.id.in_(ids))).all()
        by_id = {m.id: m for m in rows}
        missing = [i for i in ids if i not in by_id]
        if missing:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"有 {len(missing)} 个素材已被删除，请刷新素材库后重新选择",
            )

        ordered = [by_id[i] for i in ids]
        for material in ordered:
            if material.media_type != MediaType.VIDEO:
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    f"「{material.title}」不是视频，无法参与剪辑",
                )
            if not material.file_path or not Path(material.file_path).is_file():
                raise AppError(
                    ErrorCode.VALIDATION_ERROR,
                    f"「{material.title}」的源文件已不在原位置，请重新导入",
                )

        # 剪辑只需要语言模型，不要求渲染环境就绪
        self.agent_settings.llm()

        aspect = str(payload.get("aspect") or "").strip() or _guess_aspect(ordered[0])
        if aspect not in ASPECTS:
            aspect = "16:9"

        target = payload.get("target_duration")
        try:
            target = float(target) if target not in (None, "", 0) else None
        except (TypeError, ValueError):
            target = None
        if target is not None and not (3 <= target <= 900):
            raise AppError(ErrorCode.VALIDATION_ERROR, "成片时长需在 3~900 秒之间")

        params = {
            "material_ids": ids,
            "copy_text": str(payload.get("copy_text") or "").strip(),
            "request": str(payload.get("request") or "").strip(),
            "target_duration": target,
            "aspect": aspect,
            "keep_audio": bool(payload.get("keep_audio", False)),
            "add_to_library": bool(payload.get("add_to_library", True)),
            "title": str(payload.get("title") or "").strip() or None,
        }

        base = params["title"] or f"{len(ordered)} 段素材"
        task = self.tasks.create_task(
            type_=TaskType.AGENT_EDIT,
            title=f"AI 自动剪辑：{base}",
            params=params,
            max_retries=0,
        )
        position = self.tasks.queue_position(task)
        self.tasks.enqueue(task)
        self.db.commit()

        total_source = sum(float(m.duration or 0) for m in ordered)
        return {
            "task_ids": [task.id],
            "total": 1,
            "queue_position": position,
            "aspect": aspect,
            "material_count": len(ordered),
            "source_seconds": round(total_source, 1),
            # 剪辑是转码，比逐帧渲染快一个量级：按 1.2 倍成片时长 + 固定开销估
            "estimated_seconds": int((target or total_source) * 1.2 + 60),
        }

    # ---------- 产物路径 ----------

    def run_dir(self, task_id: str) -> Path:
        return self.agent_settings.work_root() / task_id


def _guess_aspect(material: Material) -> str:
    """按素材宽高推断画幅；推断不出来就用最通用的 16:9。"""
    width = float(material.width or 0)
    height = float(material.height or 0)
    if width <= 0 or height <= 0:
        return "16:9"
    ratio = width / height
    if ratio < 0.75:
        return "9:16"
    if ratio < 1.15:
        return "1:1"
    if ratio < 1.5:
        return "4:3"
    return "16:9"
