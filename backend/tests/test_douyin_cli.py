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

    service.video_text("123")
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


# ----------------------------------------------------------------------
# 能力检测：按实际安装包的 help 判断写命令，不信任超前文档
# ----------------------------------------------------------------------

_READONLY_HELP = {
    ("--version",): "douyin-open-cli version 1.0.12",
    ("--help",): """Available Commands:
  auth        登录、授权状态与退出
  help        Help about any command
  self        检查版本更新与升级
  user        查询收藏作品
  video       查询作品与文本

Flags:
  -h, --help   help
""",
    ("video", "--help"): """Available Commands:
  list   查询作品
  text   提取文案

Flags:
  -h, --help   help
""",
}

_WRITABLE_HELP = {
    ("--version",): "douyin-open-cli version 1.1.0",
    ("--help",): """Available Commands:
  auth       登录
  comment    发表与回复评论
  help       Help
  user       资料
  video      作品与投稿

Flags:
  -h, --help   help
""",
    ("video", "--help"): """Available Commands:
  list       查询作品
  publish    投稿发布
  upload     上传视频
""",
    ("comment", "--help"): """Available Commands:
  create     发表评论
  list       查询评论
  reply      回复评论
""",
}


def _fake_help(monkeypatch, table: dict[tuple[str, ...], str]) -> list[tuple[str, ...]]:
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        DouyinCliService, "resolve", lambda self: Path("D:/fake/douyin-open-cli.exe")
    )

    def run_text(self, *args: str, timeout: int = 30) -> str:
        calls.append(args)
        return table.get(args, "")

    monkeypatch.setattr(DouyinCliService, "_run_text", run_text)
    return calls


def test_capabilities_readonly_1_0_12(monkeypatch):
    DouyinCliService.clear_capability_cache()
    _fake_help(monkeypatch, _READONLY_HELP)
    data = _service().capabilities(refresh=True)

    assert data["version"] == "1.0.12"
    assert data["groups"] == ["auth", "help", "self", "user", "video"]
    assert data["readonly_only"] is True
    assert data["write"] == {
        "video_publish": False,
        "video_upload": False,
        "comment_create": False,
        "comment_reply": False,
    }
    assert data["available_extra_groups"] == []


def test_capabilities_detects_write_commands_after_upgrade(monkeypatch):
    DouyinCliService.clear_capability_cache()
    _fake_help(monkeypatch, _WRITABLE_HELP)
    data = _service().capabilities(refresh=True)

    assert data["version"] == "1.1.0"
    assert data["readonly_only"] is False
    assert data["write"]["video_publish"] is True
    assert data["write"]["video_upload"] is True
    assert data["write"]["comment_create"] is True
    assert data["write"]["comment_reply"] is True
    assert "comment" in data["available_extra_groups"]


def test_capabilities_cache_and_refresh(monkeypatch):
    DouyinCliService.clear_capability_cache()
    calls = _fake_help(monkeypatch, _READONLY_HELP)
    service = _service()

    service.capabilities()
    first = len(calls)
    service.capabilities()
    assert len(calls) == first

    service.capabilities(refresh=True)
    assert len(calls) > first


def test_api_capabilities(client, monkeypatch):
    DouyinCliService.clear_capability_cache()
    _fake_help(monkeypatch, _READONLY_HELP)
    data = unwrap(client.get("/api/v1/douyin/capabilities"))
    assert data["version"] == "1.0.12"
    assert data["readonly_only"] is True
    assert "write" in data


# ----------------------------------------------------------------------
# 19 位作品 ID：必须按字符串透传，避免前端 JS 丢精度
# ----------------------------------------------------------------------

_BIG_ID = 7708382086571855139


def test_large_ids_are_stringified_in_lists(monkeypatch):
    payload = {
        "ok": True,
        "data": {"data": {"AwemeList": [{"ItemInfo": {"BaseInfo": {"Id": _BIG_ID}}}]}},
    }
    _fake_run(monkeypatch, payload)
    service = _service()

    data = service.video_list(5)
    assert data["data"]["AwemeList"][0]["ItemInfo"]["BaseInfo"]["Id"] == str(_BIG_ID)

    data = service.favorites(5)
    assert data["data"]["AwemeList"][0]["ItemInfo"]["BaseInfo"]["Id"] == str(_BIG_ID)


def test_video_text_keeps_full_string_id(monkeypatch):
    calls = _fake_run(monkeypatch, {"ok": True, "data": {}})
    _service().video_text(str(_BIG_ID))
    assert calls[-1] == ("video", "text", "--video-id", str(_BIG_ID))


def test_api_video_text_accepts_string_id(client, monkeypatch):
    calls = _fake_run(monkeypatch, {"ok": True, "data": {"data": {"high_quality_text": "hello"}}})
    data = unwrap(client.post("/api/v1/douyin/videos/text", json={"video_id": str(_BIG_ID)}))
    assert data["data"]["high_quality_text"] == "hello"
    assert calls[-1][-1] == str(_BIG_ID)
