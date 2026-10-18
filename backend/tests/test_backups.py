"""素材备份接口测试（docs/API.md 第十四章）。"""

from __future__ import annotations

import time
from pathlib import Path

from tests.conftest import make_media_file, unwrap


def wait_task(client, task_id: str, timeout: float = 60.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.2)
    raise AssertionError(f"任务 {task_id} 超时：{last}")


def _import(client, tmp_root) -> list[dict]:
    src = tmp_root / "backup_src"
    make_media_file(src, "备份素材甲.mp4", b"backup-payload-a")
    make_media_file(src, "备份素材乙.mp3", b"backup-payload-b")
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(src)], "mode": "copy", "tags": ["备份标签"], "skip_duplicate": False},
    )
    assert resp.status_code == 202
    wait_task(client, unwrap(resp)["task_ids"][0])
    return unwrap(client.get("/api/v1/materials", params={"keyword": "备份素材", "page_size": 20}))["items"]


def test_backup_all_scope_zip(client, tmp_root):
    items = _import(client, tmp_root)
    assert items

    target = tmp_root / "backup_out"
    resp = client.post(
        "/api/v1/backups",
        json={
            "scope": "all",
            "category_ids": [],
            "material_ids": [],
            "target_path": str(target),
            "format": "zip",
            "include_meta": True,
            "compress_level": 6,
            "skip_duplicate": True,
        },
    )
    assert resp.status_code == 202, resp.text
    created = unwrap(resp)
    assert created["backup_id"]

    task = wait_task(client, created["task_id"])
    assert task["status"] == "success", task
    assert task["result"]["file_count"] >= 2
    assert task["result"]["compressed_size"] > 0

    zip_path = Path(task["result"]["target_path"])
    assert zip_path.exists() and zip_path.suffix == ".zip"

    import zipfile

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
    assert any(n.endswith(".mp4") for n in names)
    assert "metadata.json" in names

    backup = unwrap(client.get(f"/api/v1/backups/{created['backup_id']}"))
    assert backup["status"] == "success"
    assert backup["file_count"] >= 2
    assert backup["compressed_size"] > 0
    assert isinstance(backup["category_ids"], list)


def test_backup_copy_format_and_material_scope(client, tmp_root):
    items = _import(client, tmp_root)
    mid = items[0]["id"]
    target = tmp_root / "backup_copy"

    resp = client.post(
        "/api/v1/backups",
        json={
            "scope": "materials",
            "category_ids": [],
            "material_ids": [mid],
            "target_path": str(target),
            "format": "copy",
            "include_meta": False,
        },
    )
    assert resp.status_code == 202
    created = unwrap(resp)
    task = wait_task(client, created["task_id"])
    assert task["status"] == "success", task
    assert task["result"]["file_count"] == 1

    dest = Path(task["result"]["target_path"])
    assert dest.is_dir()


def test_backup_validation(client, tmp_root):
    # scope=categories 但未给 category_ids
    resp = client.post("/api/v1/backups", json={"scope": "categories", "category_ids": [], "format": "zip"})
    assert resp.status_code == 422

    # scope=materials 但未给 material_ids
    resp2 = client.post("/api/v1/backups", json={"scope": "materials", "material_ids": [], "format": "zip"})
    assert resp2.status_code == 422


def test_backup_list_and_delete(client, tmp_root):
    _import(client, tmp_root)
    created = unwrap(
        client.post(
            "/api/v1/backups",
            json={"scope": "all", "target_path": str(tmp_root / "backup_list"), "format": "zip"},
        )
    )
    wait_task(client, created["task_id"])

    listing = unwrap(client.get("/api/v1/backups", params={"page": 1, "page_size": 10}))
    assert listing["total"] >= 1
    assert listing["page"] == 1

    deleted = unwrap(client.delete(f"/api/v1/backups/{created['backup_id']}"))
    assert deleted["deleted"] is True
    assert client.get(f"/api/v1/backups/{created['backup_id']}").status_code == 404
