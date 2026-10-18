"""Celery 应用（Redis 作为 broker 与 result backend）。

单独部署 worker：
    celery -A app.tasks.celery_app:celery_app worker --loglevel=info --pool=threads --concurrency=3
"""

from __future__ import annotations

import logging

from celery import Celery

from app.core.config import config
from app.core.logging import setup_logging

logger = logging.getLogger(__name__)
setup_logging()

celery_app = Celery(
    "worktable",
    broker=config.redis_url,
    backend=config.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=False,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=3600,
)


@celery_app.task(name="worktable.run_task", bind=True)
def run_task(self, task_id: str) -> dict:  # noqa: ANN001
    """Celery 侧的任务入口，直接复用统一的执行器。"""
    from app.db import session as db_session
    from app.tasks.runner import execute_task

    # 首次导入时确保建表与种子数据存在（worker 可能先于 API 启动）
    from app.db.models import Base

    Base.metadata.create_all(bind=db_session.engine)

    result = execute_task(task_id)
    return result or {"task_id": task_id}
