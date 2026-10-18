"""任务中心模型（docs/API.md 第八章）。

- 4.3 Task 数据结构 -> TaskOut
- 8.3 任务控制      -> TaskControlOut
- 8.5 clear-finished-> ClearFinishedIn（响应 data 为 BatchDeleteOut 的 deleted_count）
- 8.6 tasks/summary -> TaskSummaryOut
"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from app.core.constants import TaskStatus, TaskType

from .common import IsoStr, IsoStrOpt, SchemaBase

__all__ = [
    "TaskOut",
    "TaskControlOut",
    "TaskSummaryOut",
    "ClearFinishedIn",
]


class TaskOut(SchemaBase):
    """任务对象（严格对齐 API.md 4.3）。时间字段一律为 ISO 字符串。"""

    id: str
    type: TaskType
    status: TaskStatus
    progress: float = 0.0
    title: str = ""
    params: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    error_code: int | None = None
    error_message: str | None = None
    retry_count: int = 0
    max_retries: int = 2
    speed: int | None = None
    downloaded_bytes: int = 0
    total_bytes: int = 0
    eta: float | None = None
    material_id: int | None = None
    ref_id: int | None = None
    parent_task_id: str | None = None
    celery_id: str | None = None
    created_at: IsoStr
    started_at: IsoStrOpt = None
    finished_at: IsoStrOpt = None


class TaskControlOut(SchemaBase):
    """8.3 任务控制（pause / resume / cancel / retry）响应 data。"""

    id: str
    status: str


class TaskSummaryOut(SchemaBase):
    """8.6 GET /api/v1/tasks/summary 响应 data。"""

    pending: int = 0
    queued: int = 0
    running: int = 0
    paused: int = 0
    success: int = 0
    failed: int = 0
    canceled: int = 0
    active: int = 0
    max_concurrent: int = 3


class ClearFinishedIn(SchemaBase):
    """8.5 POST /api/v1/tasks/clear-finished 请求体。"""

    statuses: list[TaskStatus] = Field(
        default_factory=lambda: [TaskStatus.SUCCESS, TaskStatus.CANCELED]
    )
    older_than_days: int | None = Field(default=None, ge=0, description="为空表示不限时间")
