"""指令数据集测试：三元组校验、导入、固定种子划分与 Alpaca JSONL 导出。"""

from __future__ import annotations

import json

from tests.conftest import unwrap


def _examples(prefix: str, n: int) -> list[dict[str, str]]:
    return [
        {
            "instruction": f"把第{i}段口播改写成悬念开头",
            "input": f"原文{i}",
            "output": f"改写结果{i}",
            "domain": "life",
            "source": "manual",
        }
        for i in range(n)
    ]


def test_create_and_add_examples(client):
    created = unwrap(client.post("/api/v1/instruction-datasets", json={"name": "ifeed", "domain": "life"}))
    assert created["name"] == "ifeed"
    assert created["count"] == 0

    added = unwrap(
        client.post(
            "/api/v1/instruction-datasets/ifeed/examples",
            json={"examples": _examples("a", 5)},
        )
    )
    assert added["added"] == 5
    detail = unwrap(client.get("/api/v1/instruction-datasets/ifeed"))
    assert detail["count"] == 5
    assert detail["domains"]["life"] == 5


def test_empty_output_is_rejected(client):
    unwrap(client.post("/api/v1/instruction-datasets", json={"name": "badout"}))
    resp = client.post(
        "/api/v1/instruction-datasets/badout/examples",
        json={"examples": [{"instruction": "写标题", "input": "", "output": "   "}]},
    )
    assert resp.status_code != 200
    detail = unwrap(client.get("/api/v1/instruction-datasets/badout"))
    assert detail["count"] == 0


def test_import_alpaca_jsonl(client):
    unwrap(client.post("/api/v1/instruction-datasets", json={"name": "imp"}))
    lines = [
        json.dumps({"instruction": f"任务{i}", "input": "", "output": f"答案{i}"}, ensure_ascii=False)
        for i in range(6)
    ] + ["", "  "]
    result = unwrap(
        client.post(
            "/api/v1/instruction-datasets/imp/import",
            json={"content": "\n".join(lines)},
        )
    )
    assert result["added"] == 6
    assert result["total"] == 6


def test_split_is_reproducible(client):
    unwrap(client.post("/api/v1/instruction-datasets", json={"name": "split", "split_seed": 7}))
    unwrap(
        client.post(
            "/api/v1/instruction-datasets/split/examples",
            json={"examples": _examples("s", 10)},
        )
    )
    a = unwrap(client.post("/api/v1/instruction-datasets/split/split"))
    b = unwrap(client.post("/api/v1/instruction-datasets/split/split"))
    assert a == b
    assert a["seed"] == 7
    assert a["train_count"] + a["eval_count"] == 10
    assert a["train_count"] == 8


def test_export_produces_alpaca_jsonl(client, tmp_path):
    from app.services.instruction_dataset_service import InstructionDatasetService
    from app.core.config import config

    unwrap(client.post("/api/v1/instruction-datasets", json={"name": "exp"}))
    unwrap(
        client.post(
            "/api/v1/instruction-datasets/exp/examples",
            json={"examples": _examples("e", 5)},
        )
    )
    result = unwrap(client.post("/api/v1/instruction-datasets/exp/export"))
    assert result["format"] == "alpaca-jsonl"
    assert result["train_count"] + result["eval_count"] == 5

    train = open(result["train_path"], encoding="utf-8").read().strip().splitlines()
    rows = [json.loads(line) for line in train]
    assert all({"instruction", "input", "output"} <= set(row) for row in rows)
    assert rows[0]["output"].startswith("改写结果")
