"""任务中心与首页统计接口测试（docs/API.md 第八、十六章）。"""

from __future__ import annotations

import time

from tests.conftest import unwrap

BILI_URL = "https://www.bilibili.com/video/BV1xx411c7mD"


def wait_task(client, task_id: str, timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.15)
    raise AssertionError(f"任务 {task_id} 超时未结束：{last}")


def test_task_list_and_filters(client):
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    created = unwrap(client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"]}))
    task_id = created["task_ids"][0]
    wait_task(client, task_id)

    listing = unwrap(client.get("/api/v1/tasks", params={"page": 1, "page_size": 10}))
    assert listing["total"] >= 1
    assert len(listing["items"]) <= 10

    by_type = unwrap(client.get("/api/v1/tasks", params={"type": "download"}))
    assert all(t["type"] == "download" for t in by_type["items"])

    by_status = unwrap(client.get("/api/v1/tasks", params={"status": "success"}))
    assert all(t["status"] == "success" for t in by_status["items"])

    detail = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
    assert detail["id"] == task_id
    assert detail["progress"] == 100.0
    assert detail["created_at"]
    assert detail["finished_at"]
    assert detail["max_retries"] >= 0
    assert detail["retry_count"] == 0
    for field in ("params", "result", "error_code", "error_message", "parent_task_id", "celery_id"):
        assert field in detail


def test_task_summary(client):
    data = unwrap(client.get("/api/v1/tasks/summary"))
    for key in ("pending", "queued", "running", "paused", "success", "failed", "canceled", "active", "max_concurrent"):
        assert key in data
    assert data["active"] == data["pending"] + data["queued"] + data["running"] + data["paused"]
    assert data["max_concurrent"] >= 1


def test_task_not_found(client):
    resp = client.get("/api/v1/tasks/tsk_notexist")
    assert resp.status_code == 404
    assert resp.json()["code"] == 10002


def test_task_invalid_state_transitions(client):
    """对已成功结束的任务执行 pause/cancel 应返回 30004。"""
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    created = unwrap(client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"]}))
    task_id = created["task_ids"][0]
    finished = wait_task(client, task_id)
    assert finished["status"] == "success"

    for action in ("pause", "resume", "cancel"):
        resp = client.post(f"/api/v1/tasks/{task_id}/{action}")
        assert resp.status_code == 409, f"{action} 应被拒绝"
        assert resp.json()["code"] == 30004


def test_task_retry_then_delete(client):
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    created = unwrap(client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"]}))
    task_id = created["task_ids"][0]
    wait_task(client, task_id)

    retried = unwrap(client.post(f"/api/v1/tasks/{task_id}/retry"))
    assert retried["id"] == task_id
    assert retried["status"] in {"pending", "queued", "running", "success"}
    wait_task(client, task_id)

    deleted = unwrap(client.delete(f"/api/v1/tasks/{task_id}"))
    assert deleted["deleted"] is True
    assert client.get(f"/api/v1/tasks/{task_id}").status_code == 404


def test_clear_finished_tasks(client):
    data = unwrap(
        client.post("/api/v1/tasks/clear-finished", json={"statuses": ["canceled"], "older_than_days": None})
    )
    assert "deleted_count" in data


def test_dashboard(client):
    data = unwrap(client.get("/api/v1/stats/dashboard"))
    assert "materials" in data and "downloads" in data and "tasks" in data and "storage" in data
    assert data["materials"]["total"] >= 0
    assert isinstance(data["by_platform"], list)
    assert isinstance(data["by_media_type"], list)
    assert isinstance(data["recent_tasks"], list)
    assert len(data["recent_tasks"]) <= 5
    assert isinstance(data["recent_materials"], list)
    assert len(data["recent_materials"]) <= 8
    assert "group_count" in data["duplicates"]
    assert isinstance(data["notices"], list)
    for notice in data["notices"]:
        assert {"level", "code", "message", "action"} <= set(notice)


def test_trend(client):
    data = unwrap(client.get("/api/v1/stats/trend", params={"days": 7, "metric": "download"}))
    assert data["metric"] == "download"
    assert data["days"] == 7
    assert len(data["items"]) == 7
    for item in data["items"]:
        assert item["date"]
        assert "download_count" in item and "material_count" in item and "size" in item

    invalid = client.get("/api/v1/stats/trend", params={"days": 999})
    assert invalid.status_code == 422


def test_activity(client):
    data = unwrap(client.get("/api/v1/stats/activity", params={"limit": 5}))
    assert isinstance(data["items"], list)
    assert len(data["items"]) <= 5
    for item in data["items"]:
        assert {"id", "action", "title", "detail", "target_type", "created_at"} <= set(item)
