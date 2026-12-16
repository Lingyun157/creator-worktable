"""QLoRA 训练管线测试：环境探测、命令生成、缺依赖保护与评测记录。"""

from __future__ import annotations

from pathlib import Path

from tests.conftest import unwrap

from app.core.config import config


def _export_fixture(name: str) -> Path:
    """直接落一份已导出的 Alpaca 数据集，绕过 API 依赖链。"""
    d = Path(config.data_dir) / "instruction_datasets" / "exports" / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "train.jsonl").write_text(
        '{"instruction":"写标题","input":"游戏","output":"原神新版本攻略"}\n',
        encoding="utf-8",
    )
    (d / "eval.jsonl").write_text(
        '{"instruction":"写标题","input":"","output":" cinco 个技巧"}\n',
        encoding="utf-8",
    )
    return d


def test_environment_returns_real_structure(client):
    env = unwrap(client.get("/api/v1/lora/environment"))
    assert isinstance(env["ready"], bool)
    assert isinstance(env["missing"], list)
    assert isinstance(env["cuda_available"], bool)
    assert "reasons" in env and "install_hint" in env


def test_preview_builds_command_from_export(client):
    _export_fixture("preview_ds")
    data = unwrap(
        client.post(
            "/api/v1/lora/preview_ds/preview",
            json={"base_model": "Qwen/Qwen2.5-1.5B-Instruct", "epochs": 2, "lora_r": 8},
        )
    )
    assert "train_lora.py" in data["command_text"]
    assert "--lora-r 8" in data["command_text"]
    assert "--epochs 2" in data["command_text"]
    assert "instruction_datasets" in data["command_text"]


def test_preview_rejects_missing_export(client):
    resp = client.post("/api/v1/lora/no_such/preview", json={})
    assert resp.status_code == 404


def test_start_does_not_fake_success_when_env_not_ready(client):
    """当环境缺依赖时，start 必须返回 started=false，绝不伪造训练成功。"""
    from app.services.lora_service import LoraService

    env = LoraService().environment()
    if env["ready"]:
        return  # 若本机已就绪，此保护分支不适用
    _export_fixture("start_ds")
    result = unwrap(client.post("/api/v1/lora/start_ds/start", json={"wait": False}))
    assert result["started"] is False
    assert result["environment"]["ready"] is False
    assert "reason" in result


def test_status_reports_not_trained_by_default(client):
    result = unwrap(client.get("/api/v1/lora/ghost/status"))
    assert result["trained"] is False
    assert result["summary"] is None
    assert result["log_steps"] == 0


def test_evaluations_persist_and_compute_delta(client):
    a = unwrap(
        client.post(
            "/api/v1/lora/eval_ds/evaluations",
            json={
                "baseline_model": "Qwen2.5-1.5B-Instruct",
                "tuned_model": "lora-life-v1",
                "task": "标题改写质量（人工 5 分制）",
                "baseline_score": 3.0,
                "tuned_score": 4.2,
                "note": "20 条人工盲评",
            },
        )
    )
    assert a["delta"] == 1.2
    all_evals = unwrap(client.get("/api/v1/lora/evaluations"))
    assert any(e["dataset"] == "eval_ds" for e in all_evals)


def test_train_script_rejects_missing_deps():
    """直接运行脚本时，缺依赖应清楚报错并返回码 2（不静默成功）。"""
    import subprocess
    import sys

    script = Path(__file__).resolve().parents[1] / "scripts" / "train_lora.py"
    # 用一个不存在的训练文件；脚本先检查依赖，缺依赖会先返回 2
    proc = subprocess.run(
        [sys.executable, str(script), "--train-file", "nope.jsonl", "--eval-file", "nope.jsonl"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    # 依赖齐全时会因文件不存在报 1；缺依赖时报 2。两者都不是伪装成功。
    assert proc.returncode in (1, 2)
