"""任务事件总线：把任务进度事件分发给 WebSocket 订阅者。

两种运行模式：
- inline：任务在 API 进程内的线程池执行，直接投递到本地订阅队列；
- celery：任务在独立 worker 进程执行，通过 Redis pub/sub 转发，API 进程
  的后台监听协程收到后再扇出给本地订阅队列。

无论哪种模式，`publish` 都可从任意线程安全调用。
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any

logger = logging.getLogger(__name__)


class EventBus:
    """进程内扇出 + 可选 Redis 跨进程转发。"""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._subscribers: set[asyncio.Queue] = set()
        self._lock = threading.Lock()
        self._redis_client: Any = None
        self._redis_channel = "worktable:task_events"
        self._redis_enabled = False
        self._listener_task: asyncio.Task | None = None

    # ---------------- 生命周期 ----------------

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """FastAPI 启动时绑定事件循环。"""
        self._loop = loop

    def enable_redis(self, client: Any) -> None:
        self._redis_client = client
        self._redis_enabled = True
        logger.info("任务事件总线：启用 Redis 跨进程转发")

    async def start_redis_listener(self) -> None:
        if not self._redis_enabled or self._redis_client is None:
            return
        self._listener_task = asyncio.create_task(self._listen_redis())

    async def stop_redis_listener(self) -> None:
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._listener_task = None

    async def _listen_redis(self) -> None:
        """订阅 Redis 频道，把 worker 发布的事件扇出到本地 WebSocket 订阅者。"""
        try:
            pubsub = self._redis_client.pubsub()
            await pubsub.subscribe(self._redis_channel)
            async for message in pubsub.listen():
                if message.get("type") != "message":
                    continue
                try:
                    payload = json.loads(message["data"])
                except (json.JSONDecodeError, TypeError, KeyError):
                    continue
                self._fanout_local(payload)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - 监听断开不应影响主服务
            logger.exception("Redis 事件监听异常退出")

    # ---------------- 订阅 ----------------

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        with self._lock:
            self._subscribers.discard(q)

    @property
    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)

    # ---------------- 发布 ----------------

    def publish(self, event: str, data: dict[str, Any], *, broadcast: bool = True) -> None:
        """线程安全发布事件。"""
        payload = {"event": event, "ts": int(time.time()), "data": data}

        if self._redis_enabled and self._redis_client is not None:
            try:
                self._redis_client.publish(self._redis_channel, json.dumps(payload, ensure_ascii=False))
                return  # 由本地监听协程回环扇出，避免重复推送
            except Exception:  # noqa: BLE001 - Redis 抖动时退化为本地直发
                logger.debug("Redis 发布失败，回退本地扇出", exc_info=True)

        if broadcast:
            self._fanout_local(payload)

    def _fanout_local(self, payload: dict[str, Any]) -> None:
        with self._lock:
            queues = list(self._subscribers)
        if not queues:
            return

        loop = self._loop
        if loop is None or loop.is_closed():
            return

        for q in queues:
            try:
                if _running_loop_is(loop):
                    _safe_put(q, payload)
                else:
                    loop.call_soon_threadsafe(_safe_put, q, payload)
            except RuntimeError:
                continue


def _running_loop_is(loop: asyncio.AbstractEventLoop) -> bool:
    """判断当前线程是否正跑在目标事件循环上。"""
    try:
        return asyncio.get_running_loop() is loop
    except RuntimeError:
        return False


def _safe_put(q: asyncio.Queue, payload: dict[str, Any]) -> None:
    try:
        q.put_nowait(payload)
    except asyncio.QueueFull:
        try:  # 丢弃最旧的一条，保证最新进度能送达
            q.get_nowait()
            q.put_nowait(payload)
        except Exception:  # noqa: BLE001
            pass


bus = EventBus()
