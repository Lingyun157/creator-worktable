"""任务进度 WebSocket（docs/API.md 第十七章）。"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.db.session import SessionLocal
from app.core.utils import fmt_dt
from app.services.task_service import TaskService
from app.tasks.events import bus

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_SUBSCRIPTIONS = 500
HEARTBEAT_INTERVAL = 60.0


class _Subscription:
    """单个连接的订阅状态。"""

    def __init__(self) -> None:
        self.all = False
        self.task_ids: set[str] = set()
        self.types: set[str] = set()

    def accepts(self, data: dict) -> bool:
        if self.all:
            return True
        task_id = data.get("id")
        if task_id and task_id in self.task_ids:
            return True
        task_type = data.get("type")
        return bool(task_type and task_type in self.types)


@router.websocket("/ws/tasks")
async def tasks_websocket(websocket: WebSocket) -> None:
    """任务事件推送。

    客户端消息：`{action: subscribe|unsubscribe|ping, task_ids: [], types: [], all: bool}`
    服务端事件：snapshot / task.created / task.progress / task.finished /
    task.failed / task.canceled / pong / ping
    """
    await websocket.accept()
    queue = bus.subscribe()
    sub = _Subscription()

    async def sender() -> None:
        try:
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_INTERVAL)
                except asyncio.TimeoutError:
                    await websocket.send_text(json.dumps({"event": "ping", "data": {}}, ensure_ascii=False))
                    continue
                if sub.accepts(payload.get("data") or {}):
                    await websocket.send_text(json.dumps(payload, ensure_ascii=False))
        except (WebSocketDisconnect, RuntimeError):
            # 客户端断开：在本协程内消化，避免 asyncio 记录「Task exception was never retrieved」
            return

    async def control() -> None:
        try:
            while True:
                raw = await websocket.receive_text()
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                action = msg.get("action")
                if action == "subscribe":
                    sub.all = bool(msg.get("all"))
                    for tid in msg.get("task_ids") or []:
                        if len(sub.task_ids) < MAX_SUBSCRIPTIONS:
                            sub.task_ids.add(tid)
                    sub.types = set(msg.get("types") or [])
                elif action == "unsubscribe":
                    for tid in msg.get("task_ids") or []:
                        sub.task_ids.discard(tid)
                elif action == "ping":
                    await websocket.send_text(
                        json.dumps({"event": "pong", "data": {"client_ts": msg.get("ts")}}, ensure_ascii=False)
                    )
        except (WebSocketDisconnect, RuntimeError):
            return

    try:
        await websocket.send_text(
            json.dumps({"event": "snapshot", "data": {"tasks": _snapshot()}}, ensure_ascii=False)
        )
        sender_task = asyncio.create_task(sender())
        control_task = asyncio.create_task(control())
        done, pending = await asyncio.wait({sender_task, control_task}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        # 已完成的任务若因客户端断开而抛 WebSocketDisconnect，
        # 必须显式取回异常，否则 asyncio 会记录 "Task exception was never retrieved"
        await asyncio.gather(*done, return_exceptions=True)

    except WebSocketDisconnect:
        logger.debug("WebSocket 客户端断开")
    except Exception:  # noqa: BLE001 - 单个连接异常不应影响服务
        logger.exception("WebSocket 连接异常")
    finally:
        bus.unsubscribe(queue)
        try:
            await websocket.close()
        except RuntimeError:
            pass


def _snapshot() -> list[dict]:
    """当前活跃任务快照。

    必须带上 created_at：前端 activeTasks 按 created_at 排序，快照任务若缺
    该字段会造出「半任务」，排序访问 undefined.created_at 直接抛 TypeError
    导致组件白屏（brief() 本身不含创建时间，这里显式补上）。
    """
    db = SessionLocal()
    try:
        service = TaskService(db)
        items = []
        for t in service.active_tasks():
            data = service.brief(t, include_progress=True)
            data["created_at"] = fmt_dt(t.created_at)
            items.append(data)
        return items
    except Exception:  # noqa: BLE001
        logger.exception("任务快照生成失败")
        return []
    finally:
        db.close()
