"""数据集管理 API 测试：FR-03 / FR-13。

覆盖：数据集 CRUD、样本录入与人工修正、素材血缘、固定种子划分可复现、JSONL 导出。
"""

from __future__ import annotations

import json

from app.db.session import SessionLocal
from app.db.models import Dataset, DatasetSample

from tests.conftest import unwrap


def _sample_file(tmp_root):
    p = tmp_root / "dataset_sample.png"
    p.write_bytes(b"fake-png")
    return str(p)


def test_dataset_crud(client):
    created = unwrap(client.post("/api/v1/datasets", json={"name": "游戏素材集", "domain": "game"}))
    did = created["id"]
    assert created["sample_count"] == 0

    listed = unwrap(client.get("/api/v1/datasets"))
    assert any(d["id"] == did for d in listed)

    detail = unwrap(client.get(f"/api/v1/datasets/{did}"))
    assert detail["name"] == "游戏素材集"
    assert detail["samples"] == []

    updated = unwrap(client.patch(f"/api/v1/datasets/{did}", json={"name": "游戏素材集v2"}))
    assert updated["name"] == "游戏素材集v2"

    stats = unwrap(client.get("/api/v1/datasets/stats"))
    assert stats["dataset_count"] >= 1

    deleted = unwrap(client.delete(f"/api/v1/datasets/{did}"))
    assert deleted["deleted"] is True


def test_dataset_sample_labels_and_lineage(client, tmp_root):
    f = _sample_file(tmp_root)
    did = unwrap(client.post("/api/v1/datasets", json={"name": "血缘测试"}))["id"]

    s = unwrap(
        client.post(
            f"/api/v1/datasets/{did}/samples",
            json={
                "file_path": f,
                "domain": "game",
                "labels": ["动作"],
                "label_source": "auto",
                "source_url": "https://example.com/a",
                "source_type": "bilibili",
            },
        )
    )
    assert s["labels"] == ["动作"]
    assert s["label_source"] == "auto"
    assert s["split"] == "unassigned"

    fixed = unwrap(
        client.patch(
            f"/api/v1/datasets/{did}/samples/{s['id']}",
            json={"labels": ["动作", "角色扮演"], "note": "人工复核"},
        )
    )
    assert fixed["labels"] == ["动作", "角色扮演"]
    assert fixed["label_source"] == "manual"  # 人工修正回流


def test_dataset_split_is_reproducible(client, tmp_root):
    f = _sample_file(tmp_root)
    did = unwrap(client.post("/api/v1/datasets", json={"name": "划分测试", "split_seed": 7}))["id"]
    for i in range(10):
        unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": f, "domain": "life"}))

    r1 = unwrap(client.post(f"/api/v1/datasets/{did}/split"))
    assert r1["train_count"] == 8 and r1["test_count"] == 2
    first = unwrap(client.get(f"/api/v1/datasets/{did}"))["samples"]
    splits1 = {s["id"]: s["split"] for s in first}

    r2 = unwrap(client.post(f"/api/v1/datasets/{did}/split"))
    assert r2 == r1
    second = unwrap(client.get(f"/api/v1/datasets/{did}"))["samples"]
    splits2 = {s["id"]: s["split"] for s in second}
    assert splits1 == splits2  # 同种子重复划分结果一致


def test_dataset_export_jsonl(client, tmp_root):
    f = _sample_file(tmp_root)
    did = unwrap(client.post("/api/v1/datasets", json={"name": "导出测试", "split_seed": 1}))["id"]
    unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": f, "domain": "tech", "labels": ["科技"]}))
    unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": f, "domain": "tech", "labels": ["数码"]}))
    unwrap(client.post(f"/api/v1/datasets/{did}/split"))

    out = tmp_root / "dataset_export"
    result = unwrap(client.post(f"/api/v1/datasets/{did}/export", params={"output_dir": str(out)}))
    assert result["counts"]["train"] + result["counts"]["test"] == 2
    assert (out / "manifest.json").exists()

    train_rows = [json.loads(x) for x in (out / "train.jsonl").read_text(encoding="utf-8").splitlines()]
    test_rows = [json.loads(x) for x in (out / "test.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(train_rows) + len(test_rows) == 2
    assert all("labels" in r and "source_type" in r for r in train_rows + test_rows)


def test_export_requires_split(client, tmp_root):
    f = _sample_file(tmp_root)
    did = unwrap(client.post("/api/v1/datasets", json={"name": "未划分测试"}))["id"]
    unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": f}))
    resp = client.post(
        f"/api/v1/datasets/{did}/export",
        params={"output_dir": str(tmp_root / "should_not_exist")},
    )
    assert resp.status_code < 500
    assert resp.json()["code"] != 0


def test_split_rejects_tiny_dataset(client, tmp_root):
    f = _sample_file(tmp_root)
    did = unwrap(client.post("/api/v1/datasets", json={"name": "样本过少"}))["id"]
    unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": f}))
    resp = client.post(f"/api/v1/datasets/{did}/split")
    assert resp.status_code < 500
    assert resp.json()["code"] != 0
