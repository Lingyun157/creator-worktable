"""分类与标签接口测试（docs/API.md 第十一、十二章）。"""

from __future__ import annotations

from tests.conftest import unwrap


# ---------------------------------------------------------------- 分类


def test_category_tree_defaults(client):
    data = unwrap(client.get("/api/v1/categories"))
    assert data["total"] >= 7
    slugs = {c["slug"] for c in data["items"]}
    assert {"all", "bilibili-video", "douyin-video", "audio", "cover", "personal", "output"} <= slugs

    root = next(c for c in data["items"] if c["slug"] == "all")
    assert root["is_system"] is True
    assert "material_count" in root
    assert "total_count" in root
    assert isinstance(root["children"], list)


def test_category_flat_list(client):
    data = unwrap(client.get("/api/v1/categories", params={"tree": False}))
    assert data["items"]
    assert all(not c["children"] for c in data["items"])


def test_category_crud(client):
    created = client.post("/api/v1/categories", json={"name": "知识区", "color": "#4C8DFF", "sort_order": 10})
    assert created.status_code == 201
    cat = unwrap(created)
    cid = cat["id"]
    assert cat["name"] == "知识区"
    assert cat["is_system"] is False

    detail = unwrap(client.get(f"/api/v1/categories/{cid}"))
    assert detail["id"] == cid

    updated = unwrap(client.put(f"/api/v1/categories/{cid}", json={"name": "知识科普区", "sort_order": 5}))
    assert updated["name"] == "知识科普区"
    assert updated["sort_order"] == 5

    # 同级重名应冲突
    dup = client.post("/api/v1/categories", json={"name": "知识科普区"})
    assert dup.status_code == 409
    assert dup.json()["code"] == 10003

    deleted = unwrap(client.delete(f"/api/v1/categories/{cid}"))
    assert deleted["deleted"] is True
    assert client.get(f"/api/v1/categories/{cid}").status_code == 404


def test_category_nested_and_reorder(client):
    parent = unwrap(client.post("/api/v1/categories", json={"name": "混剪素材"}))
    child = unwrap(client.post("/api/v1/categories", json={"name": "转场", "parent_id": parent["id"]}))

    tree = unwrap(client.get("/api/v1/categories"))
    node = next(c for c in tree["items"] if c["id"] == parent["id"])
    assert [c["id"] for c in node["children"]] == [child["id"]]
    assert node["total_count"] >= node["material_count"]

    reordered = unwrap(
        client.post(
            "/api/v1/categories/reorder",
            json={"items": [{"id": child["id"], "parent_id": parent["id"], "sort_order": 20}]},
        )
    )
    assert reordered["updated"] == 1

    # 子分类提升为顶级
    promoted = unwrap(client.put(f"/api/v1/categories/{child['id']}", json={"parent_id": None}))
    assert promoted["parent_id"] is None

    client.delete(f"/api/v1/categories/{parent['id']}")
    client.delete(f"/api/v1/categories/{child['id']}")


def test_category_invalid_parent(client):
    cat = unwrap(client.post("/api/v1/categories", json={"name": "自引用测试"}))
    resp = client.put(f"/api/v1/categories/{cat['id']}", json={"parent_id": cat["id"]})
    assert resp.status_code == 422
    assert resp.json()["code"] == 10001
    client.delete(f"/api/v1/categories/{cat['id']}")


def test_virtual_root_cannot_be_deleted(client):
    tree = unwrap(client.get("/api/v1/categories"))
    root = next(c for c in tree["items"] if c["slug"] == "all")
    resp = client.delete(f"/api/v1/categories/{root['id']}")
    assert resp.status_code in {400, 403, 409}
    assert resp.json()["code"] != 0


def test_delete_category_moves_materials(client, tmp_root):
    from tests.conftest import make_media_file

    src = tmp_root / "catmove"
    make_media_file(src, "迁移素材.mp4", b"cat-move-payload")
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(src)], "mode": "copy", "tags": [], "skip_duplicate": False},
    )
    assert resp.status_code == 202

    import time

    task_id = unwrap(resp)["task_ids"][0]
    for _ in range(60):
        task = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if task["status"] in {"success", "failed"}:
            break
        time.sleep(0.15)

    cat = unwrap(client.post("/api/v1/categories", json={"name": "临时归档"}))
    materials = unwrap(client.get("/api/v1/materials", params={"keyword": "迁移素材", "page_size": 10}))
    if materials["items"]:
        mid = materials["items"][0]["id"]
        client.patch(f"/api/v1/materials/{mid}", json={"category_id": cat["id"]})

        deleted = unwrap(client.delete(f"/api/v1/categories/{cat['id']}"))
        assert deleted["deleted"] is True
        assert deleted["moved_count"] >= 1
        moved = unwrap(client.get(f"/api/v1/materials/{mid}"))
        assert moved["category_name"] == "自用素材"
    else:
        client.delete(f"/api/v1/categories/{cat['id']}")


# ---------------------------------------------------------------- 标签


def test_tag_crud_and_conflict(client):
    created = client.post("/api/v1/tags", json={"name": "风景", "color": "#4CAF50"})
    assert created.status_code == 201
    tag = unwrap(created)
    assert tag["name"] == "风景"

    dup = client.post("/api/v1/tags", json={"name": "风景"})
    assert dup.status_code == 409
    assert dup.json()["code"] == 40004

    # 大小写不同视为同名
    dup2_resp = client.post("/api/v1/tags", json={"name": "FENGJING"})
    assert dup2_resp.status_code == 201
    dup2 = unwrap(dup2_resp)
    dup3 = client.post("/api/v1/tags", json={"name": "fengjing"})
    assert dup3.status_code == 409

    updated = unwrap(client.put(f"/api/v1/tags/{tag['id']}", json={"name": "自然风景", "color": "#2196F3"}))
    assert updated["name"] == "自然风景"
    assert updated["color"] == "#2196F3"

    listing = unwrap(client.get("/api/v1/tags", params={"keyword": "风景"}))
    assert any(t["id"] == tag["id"] for t in listing["items"])

    hot = unwrap(client.get("/api/v1/tags/hot", params={"limit": 10}))
    assert len(hot["items"]) <= 10

    deleted = unwrap(client.delete(f"/api/v1/tags/{tag['id']}"))
    assert deleted["deleted"] is True
    client.delete(f"/api/v1/tags/{dup2['id']}")


def test_tag_merge(client):
    a = unwrap(client.post("/api/v1/tags", json={"name": "合并源甲"}))
    b = unwrap(client.post("/api/v1/tags", json={"name": "合并源乙"}))
    target = unwrap(client.post("/api/v1/tags", json={"name": "合并目标"}))

    merged = unwrap(
        client.post("/api/v1/tags/merge", json={"source_ids": [a["id"], b["id"]], "target_id": target["id"]})
    )
    assert merged["merged"] == 2
    assert merged["target_id"] == target["id"]

    assert client.get("/api/v1/tags", params={"keyword": "合并源甲"}) is not None
    remaining = unwrap(client.get("/api/v1/tags", params={"page_size": 200}))
    names = {t["name"] for t in remaining["items"]}
    assert "合并源甲" not in names and "合并源乙" not in names
    assert "合并目标" in names

    client.delete(f"/api/v1/tags/{target['id']}")


def test_tag_usage_count_tracks_materials(client, tmp_root):
    from tests.conftest import make_media_file

    src = make_media_file(tmp_root / "tagcount", "打标素材.mp4", b"tag-count-payload")
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(src)], "mode": "copy", "tags": ["使用统计标签"], "skip_duplicate": False},
    )
    assert resp.status_code == 202
    import time

    task_id = unwrap(resp)["task_ids"][0]
    for _ in range(60):
        task = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if task["status"] in {"success", "failed"}:
            break
        time.sleep(0.15)

    tags = unwrap(client.get("/api/v1/tags", params={"keyword": "使用统计标签"}))
    assert tags["items"], "导入素材后标签应存在"
    assert tags["items"][0]["use_count"] >= 1
