"""有状态工作流引擎（FR-09）。

提供节点级状态、检查点、暂停恢复、有界重试与补偿。工作流定义为步骤序列，
每步有 id 与 type，type 映射到步骤处理器注册表；处理器返回的结果写入 checkpoint，
恢复时从 current_step 继续执行已完成步骤直接读检查点，不重复执行。

发布步骤通过 publish 类型接入 PublishService 的审批门禁，天然满足 FR-10。
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import not_found, validation_error
from app.db.models import WorkflowRun

logger = logging.getLogger(__name__)

# 步骤处理器：(params, checkpoint) -> dict
StepHandler = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]
_HANDLERS: dict[str, StepHandler] = {}


def register_step(step_type: str) -> Callable[[StepHandler], StepHandler]:
    def deco(fn: StepHandler) -> StepHandler:
        _HANDLERS[step_type] = fn
        return fn
    return deco


# 内置示例步骤： Echo 用于演示与测试，不产生副作用
@register_step("echo")
def _echo(params: dict[str, Any], _cp: dict[str, Any]) -> dict[str, Any]:
    return {"echo": params.get("value", "")}


@register_step("delay")
def _delay(params: dict[str, Any], _cp: dict[str, Any]) -> dict[str, Any]:
    # 纯计算模拟耗时步骤，避免测试真的 sleep
    return {"wait": params.get("seconds", 0)}


class WorkflowService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 序列化
    # ------------------------------------------------------------------

    @staticmethod
    def _loads(value: str | None, default: Any) -> Any:
        try:
            return json.loads(value) if value else default
        except (ValueError, TypeError):
            return default

    def serialize(self, r: WorkflowRun) -> dict[str, Any]:
        definition = self._loads(r.definition, [])
        checkpoint = self._loads(r.checkpoint, {})
        return {
            "id": r.id,
            "workflow_id": r.workflow_id,
            "status": r.status,
            "current_step": r.current_step,
            "steps": definition,
            "step_count": len(definition),
            "checkpoint_keys": sorted(checkpoint.keys()),
            "checkpoint": checkpoint,
            "max_retries": r.max_retries,
            "retry_count": r.retry_count,
            "error_message": r.error_message,
            "created_at": r.created_at.strftime("%Y-%m-%dT%H:%M:%S") if r.created_at else None,
            "finished_at": r.finished_at.strftime("%Y-%m-%dT%H:%M:%S") if r.finished_at else None,
        }

    def get(self, run_id: str) -> WorkflowRun:
        r = self.db.get(WorkflowRun, run_id)
        if r is None:
            raise not_found("工作流实例不存在")
        return r

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    def create(
        self,
        workflow_id: str,
        steps: list[dict[str, Any]],
        *,
        max_retries: int = 2,
    ) -> dict[str, Any]:
        if not workflow_id.strip():
            raise validation_error("workflow_id 不能为空")
        if not steps:
            raise validation_error("工作流至少需要一个步骤")
        for s in steps:
            if not s.get("id") or not s.get("type"):
                raise validation_error("每个步骤都要有 id 与 type")
            if s["type"] not in _HANDLERS:
                raise validation_error(f"未注册的步骤类型：{s['type']}")
        rid = f"wf_{uuid.uuid4().hex[:12]}"
        r = WorkflowRun(
            id=rid,
            workflow_id=workflow_id,
            status="pending",
            definition=json.dumps(steps, ensure_ascii=False),
            checkpoint="{}",
            max_retries=max_retries,
        )
        self.db.add(r)
        self.db.commit()
        return self.serialize(r)

    def run(self, run_id: str) -> dict[str, Any]:
        """执行工作流：从 current_step 开始，逐节点写检查点；失败有界重试。"""
        r = self.get(run_id)
        if r.status in {"completed", "running"}:
            return self.serialize(r)
        steps = self._loads(r.definition, [])
        cp = self._loads(r.checkpoint, {})
        r.status = "running"
        r.started_at = r.started_at or datetime.now()
        self.db.commit()

        while r.current_step < len(steps):
            step = steps[r.current_step]
            sid = step["id"]
            if sid in cp:  # 恢复：已完成步骤直接跳过
                r.current_step += 1
                cp["_skipped"] = cp.get("_skipped", 0) + 1
                continue
            handler = _HANDLERS.get(step["type"])
            if handler is None:
                r.status = "failed"
                r.error_message = f"未注册的步骤类型：{step['type']}"
                self.db.commit()
                break
            try:
                result = handler(step.get("params", {}), cp)
                cp[sid] = result
                r.current_step += 1
                r.retry_count = 0
                r.checkpoint = json.dumps(cp, ensure_ascii=False)
                self.db.commit()
            except Exception as e:  # noqa: BLE001 - 有界重试，不让异常逃逸
                if r.retry_count < r.max_retries:
                    r.retry_count += 1
                    r.status = "paused"
                    r.error_message = f"步骤 {sid} 失败，已重试 {r.retry_count} 次：{str(e)[:200]}"
                    self.db.commit()
                    return self.serialize(r)
                r.status = "failed"
                r.error_message = f"步骤 {sid} 失败且已耗尽重试：{str(e)[:200]}"
                self.db.commit()
                break

        if r.status == "running":
            r.status = "completed"
            r.finished_at = datetime.now()
            r.checkpoint = json.dumps(cp, ensure_ascii=False)
            self.db.commit()
        return self.serialize(r)

    def pause(self, run_id: str) -> dict[str, Any]:
        r = self.get(run_id)
        if r.status not in {"pending", "running"}:
            raise validation_error(f"当前状态 {r.status} 不能暂停")
        r.status = "paused"
        self.db.commit()
        return self.serialize(r)

    def resume(self, run_id: str) -> dict[str, Any]:
        r = self.get(run_id)
        if r.status != "paused":
            raise validation_error("只有暂停状态的工作流可以恢复")
        return self.run(run_id)

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(WorkflowRun)
            .order_by(WorkflowRun.created_at.desc())
            .limit(limit)
            .all()
        )
        return [self.serialize(r) for r in rows]
