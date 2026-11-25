"""GPT 二次元图去噪工具测试：参数校验、运行时探测、任务提交映射。

不在这里跑真实模型；模型与 torch 在 D:\\gpt洗图 的独立 venv 中，
真实链路由手工验证脚本与任务处理器覆盖。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.constants import ErrorCode, TaskType
from app.schemas.tool import AnimeDenoiseIn
from app.services.anime_denoise_service import AnimeDenoiseService
from app.services.settings_service import SettingsService
from app.services.tool_service import ToolService


def test_schema_defaults_and_bounds():
    payload = AnimeDenoiseIn(material_ids=[1])
    assert payload.method == "esrgan60_l0"
    assert payload.l0 == 0.001
    assert payload.device == "auto"
    assert payload.add_to_library is True

    with pytest.raises(ValidationError):
        AnimeDenoiseIn(material_ids=[1], method="not-a-method")
    with pytest.raises(ValidationError):
        AnimeDenoiseIn(material_ids=[1], l0=0.1)
    with pytest.raises(ValidationError):
        AnimeDenoiseIn(material_ids=[])


def test_resolve_uses_local_venv(tmp_path: Path, monkeypatch):
    script = tmp_path / "denoise.py"
    script.write_text("# stub", encoding="utf-8")
    python = tmp_path / ".venv" / "Scripts" / "python.exe"
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")

    monkeypatch.setattr(
        SettingsService, "get",
        lambda self, key, default=None: str(tmp_path) if key == "tools.anime_denoise_home" else None,
    )
    runtime = AnimeDenoiseService(SimpleNamespace()).resolve()
    assert runtime is not None
    assert runtime["script"] == str(script)
    assert runtime["python"] == str(python)
    assert runtime["models"] == str(tmp_path / "models")


def test_resolve_rejects_missing_script(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(
        SettingsService, "get",
        lambda self, key, default=None: str(tmp_path) if key == "tools.anime_denoise_home" else None,
    )
    assert AnimeDenoiseService(SimpleNamespace()).resolve() is None


def test_submit_maps_payload_to_batch(monkeypatch):
    captured: dict = {}

    def fake_require(self, *deps):
        captured["deps"] = deps

    def fake_batch(self, **kwargs):
        captured["kwargs"] = kwargs
        return {"task_ids": ["t1"], "total": 1}

    monkeypatch.setattr(ToolService, "_require", fake_require)
    monkeypatch.setattr(ToolService, "_submit_batch", fake_batch)

    result = AnimeDenoiseService(SimpleNamespace()).submit({
        "material_ids": [7],
        "method": "all",
        "l0": 0.0015,
        "device": "cuda",
        "output_dir": None,
        "add_to_library": True,
    })

    assert result["total"] == 1
    assert captured["deps"] == ("anime_denoise",)
    kwargs = captured["kwargs"]
    assert kwargs["type_"] == TaskType.ANIME_DENOISE
    assert kwargs["ids"] == [7]
    assert "material_ids" not in kwargs["params"]
    assert kwargs["params"]["method"] == "all"


def test_api_rejects_unknown_method(client):
    response = client.post(
        "/api/v1/tools/anime-denoise",
        json={"material_ids": [1], "method": "magic"},
    )
    assert response.status_code == 422


def test_tool_card_includes_anime_denoise(client):
    from tests.conftest import unwrap

    tools = unwrap(client.get("/api/v1/tools"))["tools"]
    card = next(t for t in tools if t["key"] == "anime_denoise")
    assert card["group"] == "enhance"
    assert card["endpoint"] == "/api/v1/tools/anime-denoise"
    assert card["available"] == (not card["missing_deps"])
    assert ErrorCode.TOOL_UNAVAILABLE == 50001
