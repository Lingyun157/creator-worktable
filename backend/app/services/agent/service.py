"""Agent 服务门面：能力探测 + 任务提交。

API 层只跟这里打交道，不直接碰模型客户端。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.constants import ErrorCode, TaskType
from app.core.errors import AppError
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

    # ---------- 产物路径 ----------

    def run_dir(self, task_id: str) -> Path:
        return self.agent_settings.work_root() / task_id
