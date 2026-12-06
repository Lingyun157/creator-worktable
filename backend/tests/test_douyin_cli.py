"""抖音开放 CLI 接入测试：命令映射、二维码句柄、API 与工具卡片。

测试不调用真实抖音接口，也不触碰登录态；只替换 `_run` 观察命令参数。
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api.v1.douyin import router  # noqa: F401 - 确保路由模块可导入
from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.douyin_cli_service import DouyinCliService

from tests.conftest import unwrap


@pytest.fixture(autouse=True)
def _clean_qr():
    DouyinCliService.clear_qr_sessions()
    yield
    DouyinCliService.clear_qr_sessions()


def _fake_run(monkeypatch, payload: dict):
    calls: list[tuple[str, ...]] = []

    def run(self, *args: str, timeout: int = 120) -> dict:
        calls.append(args)
        return payload

    monkeypatch.setattr(DouyinCliService, "_run", run)
    return calls


def _service() -> DouyinCliService:
    return DouyinCliService(SimpleNamespace())


def test_status_and_query_commands(monkeypatch):
    calls = _fake_run(monkeypatch, {"ok": True, "data": {"logged_in": False}})
    service = _service()

    assert service.status()["logged_in"] is False
    assert calls[-1] == ("auth", "status")

    service.video_list(10, min_time=1000, max_time=2000)
    assert calls[-1] == ("video", "list", "--count", "10", "--min-time", "1000", "--max-time", "2000")

    service.video_text(123)
    assert calls[-1] == ("video", "text", "--video-id", "123")

    service.favorites(5)
    assert calls[-1] == ("user", "favorites", "--count", "5")


def test_login_begin_returns_one_time_qr_handle(monkeypatch, tmp_path: Path):
    qr = tmp_path / "qr.png"
    qr.write_bytes(b"png")
    _fake_run(monkeypatch, {
        "ok": False,
        "data": {"status": "pending", "qr_image_path": str(qr), "expires_at": "2026-12-06T17:00:00"},
    })

    result = _service().login_begin()
    assert result["status"] == "pending"
    token = result["qr_token"]
    assert token
    assert _service().qr_image(token) == qr

    DouyinCliService.clear_qr_sessions()
    with pytest.raises(AppError) as exc:
        _service().qr_image(token)
    assert exc.value.code == ErrorCode.NOT_FOUND


def test_login_complete_clears_qr(monkeypatch, tmp_path: Path):
    qr = tmp_path / "qr.png"
    qr.write_bytes(b"png")
    payloads = [
        {"ok": False, "data": {"status": "pending", "qr_image_path": str(qr)}},
        {"ok": True, "data": {"status": "success", "logged_in": True}},
    ]

    def run(self, *args: str, timeout: int = 120) -> dict:
        return payloads.pop(0)

    monkeypatch.setattr(DouyinCliService, "_run", run)
    service = _service()
    token = service.login_begin()["qr_token"]
    result = service.login_complete()

    assert result["logged_in"] is True
    with pytest.raises(AppError):
        service.qr_image(token)


def test_api_status_returns_cli_data(client, monkeypatch):
    _fake_run(monkeypatch, {"ok": True, "data": {"logged_in": False, "credential_status": "missing"}})
    data = unwrap(client.get("/api/v1/douyin/status"))
    assert data["logged_in"] is False
    assert data["credential_status"] == "missing"


def test_api_video_list_passes_count(client, monkeypatch):
    calls = _fake_run(monkeypatch, {"ok": True, "data": {"list": [{"item_id": 1}]}})
    data = unwrap(client.post("/api/v1/douyin/videos/list", json={"count": 7}))
    assert data["list"][0]["item_id"] == 1
    assert calls[-1] == ("video", "list", "--count", "7")


def test_tool_card_includes_douyin_cli(client):
    tools = unwrap(client.get("/api/v1/tools"))["tools"]
    card = next(t for t in tools if t["key"] == "douyin_cli")
    assert card["group"] == "efficiency"
    assert card["endpoint"] == "/api/v1/douyin"
    assert card["available"] == (not card["missing_deps"])
