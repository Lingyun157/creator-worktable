"""解析超时 / 预算回归测试。

原实现的超时路径零覆盖：前端 10s 先超时、后端继续跑 60~110s，
超时被吞成 is_mock 假数据并写进 5 分钟缓存。这里把每一条都钉死。
"""

from __future__ import annotations

import time
from unittest.mock import patch

import pytest

from app.core.config import config
from app.core.constants import ErrorCode, PARSE_MOCK_CACHE_TTL
from app.core.errors import AppError
from app.services import parse_service as ps
from app.services.parsers import base, registry, ytdlp
from tests.conftest import unwrap

BILI_URL = "https://www.bilibili.com/video/BV1xx411c7mD"
SHORT_URL = "https://b23.tv/abcdefg"


class _Settings:
    def get(self, key, default=None):
        return default

    def request_timeout(self):
        return 20


# --------------------------------------------------------------------------
# 短链展开：只付一次网络代价，缓存命中不再联网
# --------------------------------------------------------------------------


def test_short_url_mapping_is_cached(monkeypatch):
    calls: list[str] = []

    def fake_resolve(url: str) -> str:
        calls.append(url)
        return BILI_URL

    # parse_service 用的是 `from ...base import resolve_short_url` 直接绑定，
    # 因此 mock 必须打在 parse_service 命名空间上，而不是 base 模块上
    monkeypatch.setattr(ps, "resolve_short_url", fake_resolve)
    ps._short_cache.clear()
    assert ps._resolve_short_cached(SHORT_URL) == BILI_URL
    assert ps._resolve_short_cached(SHORT_URL) == BILI_URL
    assert len(calls) == 1


def test_plain_url_never_opens_network():
    with patch.object(base.httpx, "Client", side_effect=AssertionError("不该联网")):
        assert base.resolve_short_url(BILI_URL) == BILI_URL


# --------------------------------------------------------------------------
# 降级链：预算耗尽必须抛 20006，不再降级成假数据
# --------------------------------------------------------------------------


def test_exhausted_deadline_raises_parse_timeout(monkeypatch):
    monkeypatch.setattr(config, "mock_mode", False)
    with pytest.raises(AppError) as ei:
        registry.parse_with_fallback(
            BILI_URL,
            platform="bilibili",
            settings=_Settings(),
            deadline=time.monotonic() - 1,
        )
    assert ei.value.code == ErrorCode.PARSE_TIMEOUT


def test_parse_endpoint_returns_20006_and_does_not_poison_cache(client, monkeypatch):
    """超时异常不能被吞成 Mock，更不能把假数据写进缓存。"""
    monkeypatch.setattr(config, "mock_mode", False)
    key = f"bilibili:{BILI_URL}:1"
    ps._cache.pop(key, None)

    def boom(*_args, **_kwargs):
        raise AppError(ErrorCode.PARSE_TIMEOUT, "解析超时，请稍后重试")

    monkeypatch.setattr(registry, "parse_with_fallback", boom)
    resp = client.post("/api/v1/parse", json={"url": BILI_URL})
    assert resp.status_code == 400
    assert resp.json()["code"] == ErrorCode.PARSE_TIMEOUT
    assert key not in ps._cache


def test_mock_result_uses_short_cache_ttl(client):
    """降级结果只短驻留，避免一次失败让接下来 5 分钟都拿到假数据。"""
    key = f"bilibili:{BILI_URL}:1"
    ps._cache.pop(key, None)
    data = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    assert data["is_mock"] is True
    expire_at, result = ps._cache[key]
    assert result.is_mock
    assert expire_at - time.time() <= PARSE_MOCK_CACHE_TTL + 0.5


# --------------------------------------------------------------------------
# 通道超时：yt-dlp 限制重试 + 硬超时不再翻倍；B站 多P 受 deadline 约束
# --------------------------------------------------------------------------


def test_ytdlp_run_json_limits_retries_and_hard_timeout(monkeypatch):
    captured: dict = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["timeout"] = kwargs.get("timeout")

        class _Proc:
            returncode = 0
            stdout = "{}"
            stderr = ""

        return _Proc()

    monkeypatch.setattr(ytdlp.subprocess, "run", fake_run)
    monkeypatch.setattr(ytdlp, "_resolve_command", lambda: ["yt-dlp"])
    ytdlp.run_json(BILI_URL, timeout=12)

    assert "--retries" in captured["cmd"]
    assert "2" in captured["cmd"]
    assert "--extractor-retries" in captured["cmd"]
    # 原来 max(timeout * 2, 30) = 60s，现在与 socket-timeout 对齐
    assert captured["timeout"] == 12


def test_bilibili_client_caps_each_request_by_deadline():
    from app.services.parsers.bilibili_api import BilibiliApiClient, BilibiliApiError

    client = BilibiliApiClient(timeout=30, deadline=time.monotonic() + 2)
    try:
        assert client._request_timeout() <= 2.01
    finally:
        client.close()

    expired = BilibiliApiClient(timeout=30, deadline=time.monotonic() - 1)
    try:
        with pytest.raises(BilibiliApiError):
            expired._request_timeout()
    finally:
        expired.close()


# --------------------------------------------------------------------------
# 批量：整体预算耗尽后逐条返回 20006，不挂死、不整体清空
# --------------------------------------------------------------------------


def test_batch_over_budget_returns_per_item_timeout(client, monkeypatch):
    monkeypatch.setattr(ps, "PARSE_BATCH_BUDGET", -1)
    data = unwrap(
        client.post("/api/v1/parse/batch", json={"urls": [BILI_URL, BILI_URL]})
    )
    assert data["total"] == 2
    assert data["failed_count"] == 2
    assert all(item["error"]["code"] == ErrorCode.PARSE_TIMEOUT for item in data["items"])
    assert [item["url"] for item in data["items"]] == [BILI_URL, BILI_URL]
