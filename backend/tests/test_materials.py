"""素材库接口测试（docs/API.md 第九章）。"""

from __future__ import annotations

import time

from tests.conftest import make_media_file, unwrap


def wait_task(client, task_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.15)
    raise AssertionError(f"任务 {task_id} 未在 {timeout}s 内结束：{last}")


def import_files(client, paths: list[str], **extra) -> dict:
    payload = {"paths": paths, "mode": "copy", "tags": ["导入测试"], "skip_duplicate": False, **extra}
    resp = client.post("/api/v1/materials/import", json=payload)
    assert resp.status_code == 202, resp.text
    data = unwrap(resp)
    task = wait_task(client, data["task_ids"][0])
    assert task["status"] == "success", task
    return task


def test_scan_directory(client, tmp_root):
    scan_dir = tmp_root / "scan"
    make_media_file(scan_dir, "a.mp4")
    make_media_file(scan_dir, "b.mp3")
    make_media_file(scan_dir, "c.txt")

    data = unwrap(client.post("/api/v1/materials/scan-dir", json={"path": str(scan_dir), "recursive": True}))
    assert data["total_files"] == 3
    assert data["supported"] == 2
    assert data["unsupported"] == 1
    assert data["total_size"] > 0
    assert data["truncated"] is False
    exts = {i["ext"] for i in data["items"]}
    assert ".txt" in exts


def test_scan_directory_invalid_path(client):
    resp = client.post("/api/v1/materials/scan-dir", json={"path": "Z:\\definitely\\missing"})
    assert resp.status_code == 400
    assert resp.json()["code"] == 40005


def test_import_and_query_materials(client, tmp_root):
    src = tmp_root / "lib"
    video = make_media_file(src, "城市夜景.mp4", b"city-night-content")
    audio = make_media_file(src, "背景音乐.mp3", b"bgm-content")

    task = import_files(client, [str(video), str(audio)])
    assert task["result"]["imported"] == 2
    assert len(task["result"]["material_ids"]) == 2

    listing = unwrap(client.get("/api/v1/materials", params={"page_size": 100}))
    assert listing["total"] >= 2
    assert "facets" in listing
    assert listing["facets"]["total_size"] > 0

    titles = {m["title"] for m in listing["items"]}
    assert "城市夜景" in titles

    # 类型判断正确
    by_title = {m["title"]: m for m in listing["items"]}
    assert by_title["城市夜景"]["media_type"] == "video"
    assert by_title["背景音乐"]["media_type"] == "audio"
    assert by_title["城市夜景"]["platform"] == "local"
    assert by_title["城市夜景"]["fingerprint"]
    assert by_title["城市夜景"]["tags"][0]["name"] == "导入测试"


def test_material_filters(client, tmp_root):
    make_media_file(tmp_root / "filters", "筛选素材甲.mp4", b"filter-a")
    make_media_file(tmp_root / "filters", "筛选素材乙.jpg", b"filter-b")
    import_files(client, [str(tmp_root / "filters")], recursive=True, tags=["筛选标签"])

    by_keyword = unwrap(client.get("/api/v1/materials", params={"keyword": "筛选素材甲"}))
    assert by_keyword["total"] >= 1

    by_type = unwrap(client.get("/api/v1/materials", params={"media_type": "image"}))
    assert all(m["media_type"] == "image" for m in by_type["items"])

    by_tag = unwrap(client.get("/api/v1/materials", params={"tag_names": ["筛选标签"]}))
    assert by_tag["total"] >= 2

    none_match = unwrap(client.get("/api/v1/materials", params={"keyword": "不存在的素材名称xyz"}))
    assert none_match["total"] == 0

    sorted_desc = unwrap(client.get("/api/v1/materials", params={"sort_by": "title", "order": "desc"}))
    titles = [m["title"] for m in sorted_desc["items"]]
    assert titles == sorted(titles, reverse=True)


def test_material_detail_update_and_delete(client, tmp_root):
    src = make_media_file(tmp_root / "detail", "待编辑素材.mp4", b"editable")
    import_files(client, [str(src)])
    material = unwrap(client.get("/api/v1/materials", params={"keyword": "待编辑素材"}))["items"][0]
    mid = material["id"]

    detail = unwrap(client.get(f"/api/v1/materials/{mid}"))
    assert detail["id"] == mid

    updated = unwrap(
        client.patch(
            f"/api/v1/materials/{mid}",
            json={"title": "已改名素材", "notes": "用于第 3 期开场", "tags": ["新标签", "备注标签"]},
        )
    )
    assert updated["title"] == "已改名素材"
    assert updated["notes"] == "用于第 3 期开场"
    assert {t["name"] for t in updated["tags"]} == {"新标签", "备注标签"}

    # 显式传 null 表示移出分类
    cleared = unwrap(client.patch(f"/api/v1/materials/{mid}", json={"category_id": None}))
    assert cleared["category_id"] is None

    deleted = unwrap(client.delete(f"/api/v1/materials/{mid}"))
    assert deleted["deleted"] is True
    assert client.get(f"/api/v1/materials/{mid}").status_code == 404


def test_material_batch_actions(client, tmp_root):
    batch_dir = tmp_root / "batch"
    for i in range(3):
        make_media_file(batch_dir, f"批量素材{i}.mp4", f"batch-{i}".encode())
    import_files(client, [str(batch_dir)], recursive=True)

    ids = [
        m["id"]
        for m in unwrap(client.get("/api/v1/materials", params={"keyword": "批量素材", "page_size": 50}))["items"]
    ]
    assert len(ids) == 3

    tag = unwrap(client.post("/api/v1/tags", json={"name": "批处理标签", "color": "#123456"}))
    result = unwrap(
        client.post("/api/v1/materials/batch", json={"ids": ids, "action": "add_tags", "tag_ids": [tag["id"]]})
    )
    assert result["affected"] == 3

    categories = unwrap(client.get("/api/v1/categories"))
    category_id = categories["items"][2]["id"]
    moved = unwrap(
        client.post(
            "/api/v1/materials/batch",
            json={"ids": ids, "action": "move_category", "category_id": category_id},
        )
    )
    assert moved["affected"] == 3

    removed = unwrap(
        client.post("/api/v1/materials/batch", json={"ids": ids, "action": "remove_tags", "tag_ids": [tag["id"]]})
    )
    assert removed["affected"] == 3

    # 部分 ID 不存在时应逐条报告失败
    partial = unwrap(
        client.post("/api/v1/materials/batch", json={"ids": ids + [999999], "action": "move_category", "category_id": None})
    )
    assert partial["affected"] == 3
    assert partial["failed"][0]["id"] == 999999

    deleted = unwrap(client.post("/api/v1/materials/batch", json={"ids": ids, "action": "delete"}))
    assert deleted["affected"] == 3


def test_material_authors_stats_and_verify(client, tmp_root):
    src = tmp_root / "authors"
    make_media_file(src, "作者素材.mp4", b"author-sample")
    import_files(client, [str(src)])

    authors = unwrap(client.get("/api/v1/materials/authors"))
    assert "items" in authors
    assert any(a["count"] >= 1 for a in authors["items"]) or authors["items"] == []

    stats = unwrap(client.get("/api/v1/materials/stats"))
    assert stats["total"] >= 1
    assert stats["total_size"] > 0
    assert "video" in stats["by_media_type"]
    assert "local" in stats["by_platform"]

    verified = unwrap(client.post("/api/v1/materials/verify", json={"ids": []}))
    assert verified["checked"] >= 1
    assert isinstance(verified["missing"], list)


def test_material_stream_and_thumbnail(client, tmp_root):
    src = make_media_file(tmp_root / "stream", "预览素材.mp4", b"0123456789" * 1000)
    import_files(client, [str(src)])
    material = unwrap(client.get("/api/v1/materials", params={"keyword": "预览素材"}))["items"][0]
    mid = material["id"]

    full = client.get(f"/api/v1/materials/{mid}/stream")
    assert full.status_code == 200
    assert full.headers["accept-ranges"] == "bytes"
    assert len(full.content) == len(b"0123456789" * 1000)

    partial = client.get(f"/api/v1/materials/{mid}/stream", headers={"Range": "bytes=0-99"})
    assert partial.status_code == 206
    assert len(partial.content) == 100
    assert partial.headers["content-range"].startswith("bytes 0-99/")

    invalid = client.get(f"/api/v1/materials/{mid}/stream", headers={"Range": "bytes=999999-1000000"})
    assert invalid.status_code == 416

    thumb = client.get(f"/api/v1/materials/{mid}/thumbnail")
    assert thumb.status_code == 200
    assert thumb.headers["content-type"].startswith("image/")


def test_material_path_and_missing_file(client, tmp_root):
    src = make_media_file(tmp_root / "pathcheck", "路径素材.mp4", b"path-sample")
    import_files(client, [str(src)])
    material = unwrap(client.get("/api/v1/materials", params={"keyword": "路径素材"}))["items"][0]

    info = unwrap(client.get(f"/api/v1/materials/{material['id']}/path"))
    assert info["exists"] is True
    assert info["size"] > 0

    # 删除物理文件后校验应标记为 missing
    from pathlib import Path

    Path(material["file_path"]).unlink()
    verified = unwrap(client.post("/api/v1/materials/verify", json={"ids": [material["id"]]}))
    assert verified["marked"] >= 1
    assert verified["missing"][0]["id"] == material["id"]

    resp = client.get(f"/api/v1/materials/{material['id']}/stream")
    assert resp.status_code == 404
    assert resp.json()["code"] == 40002


def test_duplicate_detection_and_merge(client, tmp_root):
    dup_dir = tmp_root / "dups"
    payload = b"identical-payload-for-dedup"
    make_media_file(dup_dir, "重复甲.mp4", payload)
    make_media_file(dup_dir, "重复乙.mp4", payload)
    make_media_file(dup_dir, "重复丙.mp4", payload)
    import_files(client, [str(dup_dir)], recursive=True, skip_duplicate=False)

    groups = unwrap(client.get("/api/v1/materials/duplicates", params={"page_size": 50}))
    assert groups["total"] >= 1
    target = next(g for g in groups["items"] if g["count"] >= 3)
    assert target["wasted_bytes"] > 0
    assert len(target["materials"]) == 3
    assert sum(1 for m in target["materials"] if m["recommended_keep"]) == 1

    only_dup = unwrap(client.get("/api/v1/materials", params={"only_duplicate": True, "page_size": 50}))
    assert only_dup["total"] >= 3
    assert all(m["is_duplicate"] for m in only_dup["items"])

    keep_id = target["recommended_keep_id"]
    remove_ids = [m["id"] for m in target["materials"] if m["id"] != keep_id]
    merged = unwrap(
        client.post(
            "/api/v1/materials/duplicates/merge",
            json={"keep_id": keep_id, "remove_ids": remove_ids, "delete_files": False, "merge_tags": True},
        )
    )
    assert merged["kept_id"] == keep_id
    assert merged["removed_count"] == len(remove_ids)
    assert merged["freed_bytes"] > 0

    after = unwrap(client.get("/api/v1/materials/duplicates", params={"page_size": 50}))
    assert after["total"] == groups["total"] - 1


def test_dedup_scan_task_and_clean_dry_run(client, tmp_root):
    scan_dir = tmp_root / "dedup_scan"
    payload = b"dedup-scan-payload"
    make_media_file(scan_dir, "扫描甲.mp4", payload)
    make_media_file(scan_dir, "扫描乙.mp4", payload)
    import_files(client, [str(scan_dir)], recursive=True, skip_duplicate=False)

    submitted = unwrap(
        client.post("/api/v1/materials/duplicates/scan", json={"scope": "all", "category_id": None, "ids": []})
    )
    task = wait_task(client, submitted["task_id"])
    assert task["status"] == "success"
    assert task["result"]["group_count"] >= 1

    dry = unwrap(
        client.post(
            "/api/v1/materials/dedup/clean",
            json={
                "strategy": "keep_earliest",
                "scope": "all",
                "category_id": None,
                "delete_files": False,
                "dry_run": True,
            },
        )
    )
    assert dry["dry_run"] is True
    assert dry["group_count"] >= 1
    assert dry["will_remove"] >= 1
    assert dry["will_free_bytes"] > 0
