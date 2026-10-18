"""任务执行器：统一的任务生命周期驱动。

职责：加锁防重复执行 → 状态置 running → 分派 handler → 进度/控制点回调 →
成功/失败/取消落库并广播事件。

无论任务由 Celery worker 还是进程内线程池执行，都走这一个入口。
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.constants import ErrorCode, TaskStatus, TaskType
from app.core.errors import AppError
from app.db.session import SessionLocal
from app.db.models import Task
from app.services.task_service import TaskService, loads
from app.tasks.events import bus

logger = logging.getLogger(__name__)

# 可自动重试的错误码（PRD 3.1.2-4：解析/下载失败自动重试 2 次）
RETRYABLE_CODES = {
    ErrorCode.PARSE_TIMEOUT,
    ErrorCode.PARSE_FAILED,
    ErrorCode.DOWNLOAD_FAILED,
    ErrorCode.MEDIA_PROCESS_FAILED,
}

_running_lock = threading.Lock()
_running: set[str] = set()


class TaskCanceledError(Exception):
    """任务被用户取消。"""


class TaskContext:
    """handler 与任务运行时的交互接口。"""

    def __init__(self, db: Session, task: Task) -> None:
        self.db = db
        self.task = task
        self.service = TaskService(db)
        self._last_publish = 0.0
        self._last_commit = 0.0

    # ---------- 进度 ----------

    def progress(self, value: float, **extra: Any) -> None:
        """更新进度，并按节流提交与广播。

        节流提交很重要：只 flush 不 commit 时，进度停留在未提交事务里，
        API 进程（独立连接）与其他进程读到的一直是旧值，表现为「进度条不动」。
        """
        now = time.time()
        self.task.progress = round(max(0.0, min(float(value), 100.0)), 1)
        for key, val in extra.items():
            if hasattr(self.task, key):
                setattr(self.task, key, val)
        self.db.flush()

        if now - self._last_commit >= 1.5 or value >= 100:
            self._last_commit = now
            self.db.commit()

        if now - self._last_publish >= 0.5 or value >= 100:
            self._last_publish = now
            bus.publish("task.progress", self.service.brief(self.task, include_progress=True))

    def step(self, index: int, total: int, **extra: Any) -> None:
        """按「第 index / total 项」计算百分比。"""
        percent = (index / total * 100) if total else 100.0
        self.progress(percent, **extra)

    # ---------- 控制点 ----------

    def check_control(self) -> None:
        """暂停/取消检查点。下载与转码循环中需频繁调用。"""
        while True:
            self.db.refresh(self.task)
            flag = self.task.control_flag
            if flag == "cancel":
                raise TaskCanceledError()
            if flag == "pause":
                if self.task.status != TaskStatus.PAUSED:
                    self.service.transition(self.task, TaskStatus.PAUSED, force=True)
                    self.db.commit()
                    bus.publish("task.progress", self.service.brief(self.task, include_progress=True))
                time.sleep(0.5)
                continue
            if self.task.status == TaskStatus.PAUSED:
                # 已被恢复
                self.service.transition(self.task, TaskStatus.RUNNING, force=True)
                self.db.commit()
            return

    def log(self, message: str) -> None:
        logger.info("[%s] %s", self.task.id, message)

    # ---------- 产出登记 ----------

    def link_material(self, material_id: int) -> None:
        self.task.material_id = material_id
        self.db.flush()


def execute_task(task_id: str) -> dict[str, Any] | None:
    """执行一个任务（阻塞直到结束），返回结果字典。"""
    with _running_lock:
        if task_id in _running:
            logger.warning("任务 %s 已在执行中，跳过重复调度", task_id)
            return None
        _running.add(task_id)

    db = SessionLocal()
    service = TaskService(db)
    # 只有真正跑过 handler 才需要补投重试；提前 return 的路径（不存在/终态/暂停）不补
    executed = False
    try:
        task = db.get(Task, task_id)
        if task is None:
            logger.warning("任务不存在，跳过：%s", task_id)
            return None

        if task.status in {TaskStatus.SUCCESS, TaskStatus.FAILED, TaskStatus.CANCELED}:
            logger.info("任务 %s 已处于终态（%s），跳过执行", task_id, task.status)
            return loads(task.result, None)

        if task.status == TaskStatus.PAUSED and task.control_flag != "pause":
            logger.info("任务 %s 处于暂停状态，跳过执行", task_id)
            return None

        params = loads(task.params, {}) or {}

        # 失败重试的退避等待
        if task.retry_count > 0:
            delay = _retry_delay(db)
            if delay:
                time.sleep(min(delay, 30))

        service.transition(task, TaskStatus.RUNNING, force=True)
        task.control_flag = None
        task.error_code = None
        task.error_message = None
        db.commit()
        bus.publish("task.progress", service.brief(task, include_progress=True))

        from app.tasks.jobs import HANDLERS

        handler = HANDLERS.get(task.type)
        if handler is None:
            raise AppError(ErrorCode.INTERNAL_ERROR, f"未知任务类型：{task.type}")

        ctx = TaskContext(db, task)
        ctx.log(f"开始执行 {task.type}")
        executed = True
        result = handler(ctx, params) or {}

        service.succeed(task, result)
        ctx.log("执行完成")
        return result

    except TaskCanceledError:
        task = db.get(Task, task_id)
        if task is not None:
            task.control_flag = None
            service.transition(task, TaskStatus.CANCELED, force=True)
            service._sync_ref_status(task, TaskStatus.CANCELED)
            db.commit()
            bus.publish("task.canceled", service.brief(task))
            service._refresh_parent(task.parent_task_id)
        return None

    except AppError as exc:
        task = db.get(Task, task_id)
        if task is not None:
            db.rollback()
            task = db.get(Task, task_id)
            service.fail(task, exc.code, exc.message, retryable=exc.code in RETRYABLE_CODES)
        logger.warning("任务 %s 失败：%s", task_id, exc.message)
        return None

    except Exception as exc:  # noqa: BLE001 - 兜底，保证任务不会卡在 running
        logger.exception("任务 %s 执行异常", task_id)
        task = db.get(Task, task_id)
        if task is not None:
            db.rollback()
            task = db.get(Task, task_id)
            service.fail(task, ErrorCode.INTERNAL_ERROR, f"任务执行异常：{exc}")
        return None

    finally:
        db.close()
        with _running_lock:
            _running.discard(task_id)
        if executed:
            _resubmit_retry(task_id)


def _resubmit_retry(task_id: str) -> None:
    """自动重试补投。

    `TaskService.fail()` 在重试时只把任务置为 queued 而不投递——当时执行线程
    还在 `_running` 集合里，直接投递会被 `execute_task` 的防重入守卫拒绝。
    等执行器退出 `_running` 之后再由这里补投，自动重试才真正生效。
    """
    from app.tasks.broker import submit_task

    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        if task is None or task.status != TaskStatus.QUEUED or task.retry_count <= 0:
            return
        logger.info("任务 %s 第 %d 次重试，补投执行", task_id, task.retry_count)
        submit_task(task.id)
    except Exception:  # noqa: BLE001 - 补投失败不能影响主流程收尾
        logger.exception("任务 %s 重试补投失败", task_id)
    finally:
        db.close()


def _retry_delay(db: Session) -> int:
    try:
        from app.services.settings_service import SettingsService

        return int(SettingsService(db).retry_delay())
    except Exception:  # noqa: BLE001
        return 0


def running_task_ids() -> set[str]:
    with _running_lock:
        return set(_running)
