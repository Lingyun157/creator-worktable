"""任务执行引擎选择：Celery + Redis，Redis 不可用时自动降级为进程内线程池。

`WORKTABLE_TASK_BROKER` 取值：
- `celery`：强制 Celery，Redis 不可用则启动失败；
- `inline`：强制进程内线程池，无需 Redis；
- `auto`（默认）：能连通 Redis 就走 Celery，否则降级 inline。

无论哪种模式，业务代码只调用 `submit_task(task_id)`。
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from app.core.config import config

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_mode: str | None = None
_executor: ThreadPoolExecutor | None = None


# --------------------------------------------------------------------------
# Redis 探测
# --------------------------------------------------------------------------


def redis_client():
    """返回同步 Redis 客户端；不可用时返回 None。"""
    try:
        import redis
    except ImportError:
        return None
    try:
        client = redis.Redis.from_url(
            config.redis_url,
            socket_connect_timeout=1,
            socket_timeout=2,
            decode_responses=True,
        )
        client.ping()
        return client
    except Exception:  # noqa: BLE001 - 任何连接异常都视为不可用
        return None


def redis_available() -> bool:
    return redis_client() is not None


def resolve_mode() -> str:
    """确定实际生效的执行引擎，结果缓存。"""
    global _mode
    with _lock:
        if _mode is not None:
            return _mode

        if config.task_broker == "inline":
            _mode = "inline"
        elif config.task_broker == "celery":
            _mode = "celery"
        else:  # auto
            _mode = "celery" if redis_available() else "inline"

        logger.info("任务执行引擎：%s（配置值 %s）", _mode, config.task_broker)
        return _mode


def reset_mode_cache() -> None:
    global _mode
    with _lock:
        _mode = None


# --------------------------------------------------------------------------
# 进程内线程池
# --------------------------------------------------------------------------


def get_executor() -> ThreadPoolExecutor:
    global _executor
    with _lock:
        if _executor is None:
            workers = max(1, int(config.max_concurrent))
            _executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="worktable-task")
            logger.info("初始化进程内任务线程池：并发 %d", workers)
        return _executor


def shutdown_executor(wait: bool = False) -> None:
    global _executor
    with _lock:
        if _executor is not None:
            _executor.shutdown(wait=wait, cancel_futures=False)
            _executor = None


# --------------------------------------------------------------------------
# 提交
# --------------------------------------------------------------------------


def submit_task(task_id: str) -> str:
    """把任务交给执行引擎，返回实际使用的引擎名。"""
    mode = resolve_mode()

    if mode == "celery":
        try:
            from app.tasks.celery_app import celery_app

            async_result = celery_app.send_task("worktable.run_task", args=[task_id])
            logger.info("任务 %s 已投递 Celery：%s", task_id, async_result.id)
            return "celery"
        except Exception:  # noqa: BLE001 - Celery/Redis 异常时降级，保证任务不丢
            logger.warning("Celery 投递失败，降级为进程内执行：%s", task_id, exc_info=True)

    from app.tasks.runner import execute_task

    get_executor().submit(execute_task, task_id)
    return "inline"
