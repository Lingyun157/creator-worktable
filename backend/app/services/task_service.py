"""任务中心服务：创建、入队、状态流转、进度更新、事件发布。

所有任务（下载/导入/转换/截取/分离/压缩/字幕/裁剪/备份/查重）都经此模块，
API 路由与后台执行器共用同一套语义，保证状态机与 docs/API.md 2.6 一致。
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import (
    ALLOWED_TRANSITIONS,
    ACTIVE_STATUSES,
    QUEUE_MAX_SIZE,
    TASK_ID_PREFIX,
    TASK_TYPE_NAMES,
    TERMINAL_STATUSES,
    ErrorCode,
    TaskStatus,
    TaskType,
)
from app.core.errors import AppError, invalid_task_state, not_found
from app.core.utils import fmt_dt
from app.db.models import Task
from app.tasks.events import bus

logger = logging.getLogger(__name__)


def new_task_id() -> str:
    return f"{TASK_ID_PREFIX}{uuid.uuid4().hex[:8]}"


#: 任务类型 -> 操作动态 action 名称
ACTIVITY_ACTION: dict[str, str] = {
    TaskType.DOWNLOAD: "download",
    TaskType.IMPORT: "import",
    TaskType.CONVERT: "convert",
    TaskType.TRIM: "trim",
    TaskType.EXTRACT_AUDIO: "extract_audio",
    TaskType.COMPRESS: "compress",
    TaskType.SUBTITLE: "subtitle",
    TaskType.CROP_COVER: "crop_cover",
    TaskType.BACKUP: "backup",
    TaskType.DEDUP_SCAN: "dedup",
}


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def loads(raw: str | None, default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return default


class TaskService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 创建与入队
    # ------------------------------------------------------------------

    def queue_size(self) -> int:
        return int(
            self.db.scalar(
                select(func.count(Task.id)).where(Task.status.in_([TaskStatus.PENDING, TaskStatus.QUEUED]))
            )
            or 0
        )

    def create_task(
        self,
        *,
        type_: str,
        title: str,
        params: dict[str, Any] | None = None,
        ref_id: int | None = None,
        parent_task_id: str | None = None,
        material_id: int | None = None,
        max_retries: int | None = None,
        is_mock: bool = False,
    ) -> Task:
        """创建任务记录（状态 pending，不自动入队）。"""
        if self.queue_size() >= QUEUE_MAX_SIZE:
            raise AppError(ErrorCode.QUEUE_FULL, f"队列已满（上限 {QUEUE_MAX_SIZE}），请等待现有任务完成")

        task = Task(
            id=new_task_id(),
            type=type_,
            status=TaskStatus.PENDING,
            progress=0.0,
            title=title[:255],
            params=dumps(params or {}),
            retry_count=0,
            max_retries=max_retries if max_retries is not None else 2,
            ref_id=ref_id,
            parent_task_id=parent_task_id,
            material_id=material_id,
            is_mock=is_mock,
        )
        self.db.add(task)
        self.db.flush()
        return task

    def enqueue(self, task: Task) -> Task:
        """入队并提交给执行引擎。"""
        self.transition(task, TaskStatus.QUEUED)
        self.db.commit()

        bus.publish("task.created", self.brief(task))

        from app.tasks.broker import submit_task

        try:
            submit_task(task.id)
        except Exception as exc:  # noqa: BLE001 - 入队失败需反映到任务状态
            logger.exception("任务 %s 入队失败", task.id)
            self.fail(task, ErrorCode.INTERNAL_ERROR, f"任务入队失败：{exc}")
        return task

    def create_and_enqueue(self, **kwargs: Any) -> Task:
        task = self.create_task(**kwargs)
        return self.enqueue(task)

    def queue_position(self, task: Task) -> int:
        """返回该任务在待执行队列中的位次（1 起）。"""
        if task.status not in {TaskStatus.PENDING, TaskStatus.QUEUED}:
            return 0
        ahead = self.db.scalar(
            select(func.count(Task.id)).where(
                Task.status.in_([TaskStatus.PENDING, TaskStatus.QUEUED]),
                Task.created_at <= task.created_at,
                Task.id != task.id,
            )
        )
        return int(ahead or 0) + 1

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def get(self, task_id: str) -> Task:
        task = self.db.get(Task, task_id)
        if task is None:
            raise not_found(f"任务不存在：{task_id}")
        return task

    def list(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        types: list[str] | None = None,
        statuses: list[str] | None = None,
        ref_id: int | None = None,
        keyword: str | None = None,
        active_only: bool = False,
    ) -> tuple[list[Task], int]:
        stmt = select(Task)
        count_stmt = select(func.count(Task.id))

        conditions = []
        if types:
            conditions.append(Task.type.in_(types))
        if statuses:
            conditions.append(Task.status.in_(statuses))
        if active_only:
            conditions.append(Task.status.in_(list(ACTIVE_STATUSES)))
        if ref_id is not None:
            conditions.append(Task.ref_id == ref_id)
        if keyword:
            conditions.append(Task.title.like(f"%{keyword}%"))

        for cond in conditions:
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        total = int(self.db.scalar(count_stmt) or 0)
        rows = list(
            self.db.scalars(
                stmt.order_by(Task.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
            ).all()
        )
        return rows, total

    def summary(self) -> dict[str, Any]:
        rows = self.db.execute(select(Task.status, func.count(Task.id)).group_by(Task.status)).all()
        counts = {status: int(cnt) for status, cnt in rows}
        for status in TaskStatus:
            counts.setdefault(status, 0)

        from app.core.config import config

        return {
            "pending": counts.get(TaskStatus.PENDING, 0),
            "queued": counts.get(TaskStatus.QUEUED, 0),
            "running": counts.get(TaskStatus.RUNNING, 0),
            "paused": counts.get(TaskStatus.PAUSED, 0),
            "success": counts.get(TaskStatus.SUCCESS, 0),
            "failed": counts.get(TaskStatus.FAILED, 0),
            "canceled": counts.get(TaskStatus.CANCELED, 0),
            "active": sum(counts.get(s, 0) for s in ACTIVE_STATUSES),
            "max_concurrent": int(config.max_concurrent),
        }

    def active_tasks(self, limit: int = 50) -> list[Task]:
        return list(
            self.db.scalars(
                select(Task)
                .where(Task.status.in_(list(ACTIVE_STATUSES)))
                .order_by(Task.created_at.asc())
                .limit(limit)
            ).all()
        )

    # ------------------------------------------------------------------
    # 状态流转
    # ------------------------------------------------------------------

    def transition(self, task: Task, new_status: str, *, force: bool = False) -> Task:
        """按状态机迁移；非法迁移抛 INVALID_TASK_STATE。"""
        if not force and new_status not in ALLOWED_TRANSITIONS.get(task.status, set()):
            raise invalid_task_state(task.status, new_status)
        task.status = new_status
        if new_status == TaskStatus.RUNNING and task.started_at is None:
            task.started_at = datetime.now()
        if new_status in TERMINAL_STATUSES:
            task.finished_at = datetime.now()
        self.db.flush()
        return task

    def update_progress(self, task: Task, progress: float, **extra: Any) -> None:
        task.progress = round(max(0.0, min(float(progress), 100.0)), 1)
        for key, value in extra.items():
            if hasattr(task, key):
                setattr(task, key, value)
        self.db.flush()
        bus.publish("task.progress", self.brief(task, include_progress=True))

    def succeed(self, task: Task, result: dict[str, Any] | None = None) -> Task:
        task.progress = 100.0
        task.result = dumps(result or {})
        task.error_code = None
        task.error_message = None
        task.speed = None
        task.eta = None
        self.transition(task, TaskStatus.SUCCESS, force=True)
        self.db.commit()

        materials = (result or {}).get("material_ids") or []
        bus.publish(
            "task.finished",
            {
                **self.brief(task),
                "progress": 100.0,
                "material_id": task.material_id or (materials[0] if materials else None),
                "ref_id": task.ref_id,
                "result": result or {},
                "duration": self._elapsed(task),
            },
        )
        self._refresh_parent(task.parent_task_id)
        self._record_activity(task, result or {})
        return task

    # ------------------------------------------------------------------
    # 操作动态（首页「最近动态」数据源）
    # ------------------------------------------------------------------

    def _record_activity(self, task: Task, result: dict[str, Any]) -> None:
        from app.services.stats_service import record_activity

        action = ACTIVITY_ACTION.get(task.type, task.type)
        materials = result.get("material_ids") or []
        target_id = (materials[0] if materials else None) or task.material_id

        if task.type == TaskType.DOWNLOAD and result.get("is_mock"):
            detail = "模拟模式：未产生实际文件"
        elif result.get("output_paths"):
            from app.core.utils import human_size

            detail = f"{TASK_TYPE_NAMES.get(task.type, task.type)}完成 · {human_size(result.get('file_size') or 0)}"
        elif materials:
            detail = f"入库 {len(materials)} 个素材"
        else:
            detail = f"{TASK_TYPE_NAMES.get(task.type, task.type)}完成"

        try:
            record_activity(
                self.db,
                action=action,
                title=task.title,
                detail=detail,
                target_type="material" if target_id else "task",
                target_id=target_id,
            )
            self.db.commit()
        except Exception:  # noqa: BLE001 - 动态记录失败不影响任务结果
            logger.debug("记录操作动态失败：%s", task.id, exc_info=True)

    def fail(self, task: Task, code: int, message: str, *, retryable: bool = False) -> Task:
        task.error_code = code
        task.error_message = message
        task.control_flag = None
        task.speed = None
        task.eta = None

        if retryable and task.retry_count < task.max_retries:
            task.retry_count += 1
            logger.warning("任务 %s 第 %d 次失败，将自动重试：%s", task.id, task.retry_count, message)
            task.status = TaskStatus.QUEUED
            self.db.commit()
            bus.publish("task.progress", {**self.brief(task), "error_message": message, "retry_count": task.retry_count})

            from app.tasks.broker import submit_task

            # 简单的退避：交给执行器处理（重试间隔由 runner 内 sleep 控制）
            submit_task(task.id)
            return task

        self.transition(task, TaskStatus.FAILED, force=True)
        task.finished_at = datetime.now()
        self.db.commit()
        bus.publish(
            "task.failed",
            {
                **self.brief(task),
                "error_code": code,
                "error_message": message,
                "retry_count": task.retry_count,
            },
        )
        self._refresh_parent(task.parent_task_id)
        return task

    def cancel(self, task: Task) -> Task:
        if task.status in TERMINAL_STATUSES:
            raise invalid_task_state(task.status, "cancel")

        if task.status == TaskStatus.RUNNING:
            # 运行中：置标志位，由执行器在下一个检查点自行终止
            task.control_flag = "cancel"
            self.db.commit()
            return task

        task.control_flag = None
        self.transition(task, TaskStatus.CANCELED, force=True)
        self.db.commit()
        bus.publish("task.canceled", self.brief(task))
        self._refresh_parent(task.parent_task_id)
        return task

    def pause(self, task: Task) -> Task:
        if task.status == TaskStatus.RUNNING:
            task.control_flag = "pause"
            self.transition(task, TaskStatus.PAUSED)
        elif task.status == TaskStatus.QUEUED:
            self.transition(task, TaskStatus.PAUSED)
        else:
            raise invalid_task_state(task.status, "pause")
        self.db.commit()
        bus.publish("task.progress", self.brief(task))
        return task

    def resume(self, task: Task) -> Task:
        if task.status != TaskStatus.PAUSED:
            raise invalid_task_state(task.status, "resume")
        task.control_flag = None
        self.transition(task, TaskStatus.QUEUED)
        self.db.commit()

        from app.tasks.broker import submit_task

        submit_task(task.id)
        bus.publish("task.progress", self.brief(task))
        return task

    def retry(self, task: Task, *, reset_progress: bool = True) -> Task:
        if task.status == TaskStatus.RUNNING:
            raise invalid_task_state(task.status, "retry")
        task.retry_count = 0
        task.error_code = None
        task.error_message = None
        task.control_flag = None
        task.finished_at = None
        task.result = None
        if reset_progress:
            task.progress = 0.0
        task.status = TaskStatus.QUEUED
        self.db.commit()

        from app.tasks.broker import submit_task

        submit_task(task.id)
        bus.publish("task.progress", self.brief(task))
        return task

    def delete(self, task_id: str) -> bool:
        task = self.db.get(Task, task_id)
        if task is None:
            return False
        if task.status == TaskStatus.RUNNING:
            raise invalid_task_state(task.status, "delete")
        self.db.delete(task)
        self.db.flush()
        return True

    def clear_finished(self, statuses: list[str], older_than_days: int | None) -> int:
        from datetime import timedelta

        stmt = select(Task).where(Task.status.in_(statuses))
        if older_than_days:
            cutoff = datetime.now() - timedelta(days=older_than_days)
            stmt = stmt.where(Task.finished_at.isnot(None), Task.finished_at < cutoff)
        rows = list(self.db.scalars(stmt).all())
        for row in rows:
            self.db.delete(row)
        self.db.flush()
        return len(rows)

    # ------------------------------------------------------------------
    # 序列化
    # ------------------------------------------------------------------

    def brief(self, task: Task, *, include_progress: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": task.id,
            "type": task.type,
            "status": task.status,
            "title": task.title,
        }
        if include_progress:
            data.update(
                {
                    "progress": task.progress,
                    "speed": task.speed,
                    "downloaded_bytes": task.downloaded_bytes,
                    "total_bytes": task.total_bytes,
                    "eta": task.eta,
                }
            )
        return data

    def serialize(self, task: Task) -> dict[str, Any]:
        return {
            "id": task.id,
            "type": task.type,
            "status": task.status,
            "progress": task.progress,
            "title": task.title,
            "params": loads(task.params, {}),
            "result": loads(task.result, None),
            "error_code": task.error_code,
            "error_message": task.error_message,
            "retry_count": task.retry_count,
            "max_retries": task.max_retries,
            "speed": task.speed,
            "downloaded_bytes": task.downloaded_bytes,
            "total_bytes": task.total_bytes,
            "eta": task.eta,
            "material_id": task.material_id,
            "ref_id": task.ref_id,
            "parent_task_id": task.parent_task_id,
            "celery_id": task.celery_id,
            "created_at": fmt_dt(task.created_at),
            "started_at": fmt_dt(task.started_at),
            "finished_at": fmt_dt(task.finished_at),
        }

    @staticmethod
    def _elapsed(task: Task) -> float | None:
        if task.started_at and task.finished_at:
            return round((task.finished_at - task.started_at).total_seconds(), 1)
        return None

    # ------------------------------------------------------------------
    # 父任务（合集/批量下载）聚合
    # ------------------------------------------------------------------

    def _refresh_parent(self, parent_id: str | None) -> None:
        """子任务状态变化后刷新父任务进度；全部结束时聚合产出。"""
        if not parent_id:
            return
        parent = self.db.get(Task, parent_id)
        if parent is None or parent.parent_task_id is not None:
            return
        children = list(self.db.scalars(select(Task).where(Task.parent_task_id == parent_id)).all())
        if not children:
            return

        parent.progress = round(sum(c.progress for c in children) / len(children), 1)
        done = [c for c in children if c.status in TERMINAL_STATUSES]
        if len(done) < len(children):
            self.db.flush()
            bus.publish("task.progress", self.brief(parent, include_progress=True))
            return

        material_ids: list[int] = []
        output_paths: list[str] = []
        file_size = 0
        for child in children:
            res = loads(child.result, {}) or {}
            material_ids.extend(res.get("material_ids") or [])
            output_paths.extend(res.get("output_paths") or [])
            file_size += int(res.get("file_size") or 0)

        failed = [c for c in children if c.status == TaskStatus.FAILED]
        canceled = [c for c in children if c.status == TaskStatus.CANCELED]
        result = {
            "material_ids": material_ids,
            "output_paths": output_paths,
            "file_size": file_size,
            "children_total": len(children),
            "children_failed": len(failed),
            "children_canceled": len(canceled),
        }

        if len(failed) == len(children):
            self.fail(parent, failed[0].error_code or ErrorCode.DOWNLOAD_FAILED, f"{len(failed)} 个子任务全部失败")
        elif len(canceled) == len(children):
            self.transition(parent, TaskStatus.CANCELED, force=True)
            self.db.commit()
            bus.publish("task.canceled", self.brief(parent))
        else:
            self.succeed(parent, result)
