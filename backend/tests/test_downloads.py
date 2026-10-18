"""下载与下载记录接口测试（docs/API.md 第七章）。"""

from __future__ import annotations

import time

from tests.conftest import unwrap

BILI_URL = "https://www.bilibili.com/video/BV1xx411c7mD"
DOUYIN_URL = "https://www.douyin.com/video/7300000000000000000"


def wait_task(client, task_id: str, timeout: float = 15.0) -> dict:
    """轮询任务直到进入终态。"""
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.15)
    raise AssertionError(f"任务 {task_id} 未在 {timeout}s 内结束，最后状态：{last}")


def test_create_download_from_token(client):
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    resp = client.post(
        "/api/v1/downloads",
        json={
            "parse_token": parsed["parse_token"],
            "media_type": "video",
            "quality": "1080p",
            "tags": ["测试标签"],
        },
    )
    assert resp.status_code == 202
    data = unwrap(resp)
    assert data["total"] == 1
    assert data["task_ids"]

    task = wait_task(client, data["task_ids"][0])
    assert task["type"] == "download"
    assert task["status"] == "success"
    # 模拟模式下不产生伪造素材文件
    assert task["result"]["is_mock"] is True
    assert task["result"]["material_ids"] == []

    record_id = task["ref_id"]
    record = unwrap(client.get(f"/api/v1/downloads/{record_id}"))
    assert record["status"] == "success"
    assert record["requested_quality"] == "1080p"
    assert record["platform"] == "bilibili"


def test_mock_mode_download_never_touches_network(client):
    """回归用例：模拟模式下 B站 下载绝不能真实联网。

    曾经 B站 原生通道新增了「按 content_id 反查 bvid/cid」的兜底，而该兜底
    排在 mock 判断之前，导致 `WORKTABLE_MOCK_MODE=true` 的测试环境/离线演示
    依然真实下载了 93MB 视频，整套测试从 12 秒涨到 468 秒。
    """
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    started = time.time()
    created = unwrap(
        client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"], "quality": "1080p"})
    )
    task = wait_task(client, created["task_ids"][0], timeout=30)
    elapsed = time.time() - started

    assert task["status"] == "success"
    assert task["result"]["is_mock"] is True
    assert task["result"]["output_paths"] == []
    assert task["result"]["file_size"] == 0
    assert elapsed < 10, f"模拟模式下载耗时 {elapsed:.1f}s，疑似发起了真实网络请求"


def test_create_download_requires_url_or_token(client):
    resp = client.post("/api/v1/downloads", json={"quality": "720p"})
    assert resp.status_code == 422
    assert resp.json()["code"] == 10001


def test_create_download_invalid_quality(client):
    resp = client.post("/api/v1/downloads", json={"url": BILI_URL, "quality": "8k"})
    assert resp.status_code == 422


def test_collection_download_creates_parent_and_children(client):
    url = "https://space.bilibili.com/12345678/collectiondetail?sid=100"
    parsed = unwrap(client.post("/api/v1/parse", json={"url": url}))
    assert parsed["is_collection"] is True
    count = len(parsed["items"])

    data = unwrap(
        client.post(
            "/api/v1/downloads",
            json={"parse_token": parsed["parse_token"], "collection": {"all": True, "indexes": []}},
        )
    )
    # 1 个父任务 + N 个子任务
    assert data["total"] == count + 1

    tasks = [unwrap(client.get(f"/api/v1/tasks/{tid}")) for tid in data["task_ids"]]
    parents = [t for t in tasks if t["parent_task_id"] is None]
    children = [t for t in tasks if t["parent_task_id"] is not None]
    assert len(parents) == 1
    assert len(children) == count
    assert all(c["parent_task_id"] == parents[0]["id"] for c in children)


def test_collection_download_selected_indexes(client):
    url = "https://space.bilibili.com/12345678/collectiondetail?sid=100"
    parsed = unwrap(client.post("/api/v1/parse", json={"url": url}))

    # 只选 1 集：无需父任务聚合，直接返回 1 个子任务
    single = unwrap(
        client.post(
            "/api/v1/downloads",
            json={"parse_token": parsed["parse_token"], "collection": {"all": False, "indexes": [1]}},
        )
    )
    assert single["total"] == 1

    # 选 2 集：父任务 + 2 个子任务
    multi = unwrap(
        client.post(
            "/api/v1/downloads",
            json={"parse_token": parsed["parse_token"], "collection": {"all": False, "indexes": [1, 2]}},
        )
    )
    assert multi["total"] == 3
    tasks = [unwrap(client.get(f"/api/v1/tasks/{tid}")) for tid in multi["task_ids"]]
    assert len([t for t in tasks if t["parent_task_id"] is None]) == 1
    assert len([t for t in tasks if t["parent_task_id"] is not None]) == 2


def test_batch_download(client):
    resp = client.post(
        "/api/v1/downloads/batch",
        json={
            "items": [
                {"url": BILI_URL, "quality": "720p"},
                {"url": DOUYIN_URL, "media_type": "audio", "quality": "audio_only"},
            ],
            "defaults": {"auto_add_to_library": True},
        },
    )
    assert resp.status_code == 202
    data = unwrap(resp)
    assert data["total"] == 2
    assert len(data["task_ids"]) == 2

    records = unwrap(client.get("/api/v1/downloads", params={"page_size": 100}))
    urls = {r["url"] for r in records["items"]}
    assert BILI_URL in urls and DOUYIN_URL in urls


def test_download_list_filters_and_pagination(client):
    data = unwrap(client.get("/api/v1/downloads", params={"page": 1, "page_size": 5}))
    assert data["page"] == 1
    assert data["page_size"] == 5
    assert data["pages"] >= 1
    assert len(data["items"]) <= 5

    filtered = unwrap(client.get("/api/v1/downloads", params={"platform": "douyin"}))
    assert all(r["platform"] == "douyin" for r in filtered["items"])

    by_keyword = unwrap(client.get("/api/v1/downloads", params={"keyword": "BV1xx411c7mD"}))
    assert by_keyword["total"] >= 1

    by_status = unwrap(client.get("/api/v1/downloads", params={"status": "success"}))
    assert all(r["status"] == "success" for r in by_status["items"])


def test_download_summary(client):
    data = unwrap(client.get("/api/v1/downloads/summary"))
    assert data["total"] >= 1
    assert 0 <= data["success_rate"] <= 100
    assert "bilibili" in data["by_platform"]


def test_download_retry_and_delete(client):
    parsed = unwrap(client.post("/api/v1/parse", json={"url": DOUYIN_URL}))
    created = unwrap(
        client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"], "quality": "720p"})
    )
    task = wait_task(client, created["task_ids"][0])
    record_id = task["ref_id"]

    retried = unwrap(client.post(f"/api/v1/downloads/{record_id}/retry"))
    assert retried["status"] in {"pending", "queued", "running", "success"}
    wait_task(client, retried["task_id"])

    deleted = unwrap(client.delete(f"/api/v1/downloads/{record_id}"))
    assert deleted["deleted"] is True

    missing = client.get(f"/api/v1/downloads/{record_id}")
    assert missing.status_code == 404
    assert missing.json()["code"] == 10002


def test_download_open_folder_without_file(client):
    """模拟模式下没有文件，打开位置应返回 40002。"""
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    created = unwrap(client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"]}))
    task = wait_task(client, created["task_ids"][0])

    resp = client.post(f"/api/v1/downloads/{task['ref_id']}/open-folder")
    assert resp.status_code == 404
    assert resp.json()["code"] == 40002


def test_download_batch_delete(client):
    parsed = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    created = unwrap(client.post("/api/v1/downloads", json={"parse_token": parsed["parse_token"]}))
    task = wait_task(client, created["task_ids"][0])

    result = unwrap(
        client.request(
            "DELETE",
            "/api/v1/downloads",
            json={"ids": [task["ref_id"]], "delete_file": False},
        )
    )
    assert result["deleted_count"] == 1
