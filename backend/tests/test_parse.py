"""链接解析接口测试（docs/API.md 第六章）。

测试环境通过 WORKTABLE_MOCK_MODE 强制模拟模式，验证：
平台识别、短链与文案提取、合集展开、参数校验、错误码、批量部分失败。
"""

from __future__ import annotations

import pytest

from tests.conftest import unwrap

BILI_URL = "https://www.bilibili.com/video/BV1xx411c7mD"
DOUYIN_URL = "https://www.douyin.com/video/7300000000000000000"
COLLECTION_URL = "https://space.bilibili.com/12345678/collectiondetail?sid=100"


def test_parse_bilibili(client):
    data = unwrap(client.post("/api/v1/parse", json={"url": BILI_URL}))
    assert data["platform"] == "bilibili"
    assert data["content_type"] == "video"
    assert data["is_mock"] is True  # 模拟模式标记
    assert data["title"]
    assert data["author"]["name"]
    assert data["parse_token"]  # 解析凭证，供下载复用
    assert data["expires_in"] > 0

    item = data["items"][0]
    assert item["qualities"], "必须返回可选清晰度"
    codes = [q["code"] for q in item["qualities"]]
    assert "1080p" in codes
    assert item["watermark_free"] is True
    assert set(item["available_media_types"]) == {"video", "audio", "image"}


def test_parse_douyin(client):
    data = unwrap(client.post("/api/v1/parse", json={"url": DOUYIN_URL}))
    assert data["platform"] == "douyin"
    assert data["content_id"] == "7300000000000000000"


def test_parse_extracts_url_from_share_text(client):
    """抖音分享文案里夹带链接时应能自动提取。"""
    text = f"7.68 复制打开抖音，看看【某某】的作品 {DOUYIN_URL} 复制此链接"
    data = unwrap(client.post("/api/v1/parse", json={"url": text}))
    assert data["platform"] == "douyin"


def test_parse_collection_expands_items(client):
    data = unwrap(client.post("/api/v1/parse", json={"url": COLLECTION_URL, "expand_collection": True}))
    assert data["is_collection"] is True
    assert data["content_type"] == "collection"
    assert len(data["items"]) >= 2
    assert [i["index"] for i in data["items"]] == list(range(1, len(data["items"]) + 1))


def test_parse_unsupported_platform(client):
    resp = client.post("/api/v1/parse", json={"url": "https://www.youtube.com/watch?v=abcdefghijk"})
    assert resp.status_code == 400
    assert resp.json()["code"] == 20002


def test_parse_invalid_url(client):
    resp = client.post("/api/v1/parse", json={"url": "not-a-url"})
    assert resp.status_code in {400, 422}
    assert resp.json()["code"] in {20001, 20002}


def test_parse_missing_url_param(client):
    resp = client.post("/api/v1/parse", json={})
    assert resp.status_code == 422
    assert resp.json()["code"] == 10001


def test_parse_batch_partial_failure(client):
    resp = client.post(
        "/api/v1/parse/batch",
        json={"urls": [BILI_URL, "https://www.youtube.com/watch?v=abcdefghijk", DOUYIN_URL]},
    )
    data = unwrap(resp)
    assert data["total"] == 3
    assert data["success_count"] == 2
    assert data["failed_count"] == 1
    failed = [i for i in data["items"] if not i["success"]][0]
    assert failed["error"]["code"] == 20002
    assert failed["result"] is None


def test_parse_batch_over_limit(client):
    resp = client.post("/api/v1/parse/batch", json={"urls": [BILI_URL] * 51})
    assert resp.status_code == 422
    assert resp.json()["code"] == 10001


@pytest.mark.parametrize(
    "url,platform",
    [
        ("https://b23.tv/abcdefg", "bilibili"),
        ("https://v.douyin.com/abcdefg/", "douyin"),
        ("https://www.bilibili.com/video/av123456", "bilibili"),
    ],
)
def test_platform_detection(client, url, platform):
    data = unwrap(client.post("/api/v1/parse", json={"url": url}))
    assert data["platform"] == platform


# --------------------------------------------------------------------------
# 水印来源与「优先无水印直链」开关
# --------------------------------------------------------------------------


def test_watermark_setting_actually_switches_douyin_url():
    """设置项 download.remove_watermark 必须真的影响抖音直链选择，不能是装饰开关。

    抖音的 play_addr.url_list 最后一个是客户端无叠加水印的那份，首个是官方默认分发。
    """
    from app.services.parsers.douyin_api import _extract_video_url

    detail = {"video": {"play_addr": {"url_list": ["https://a/default.mp4", "https://b/clean.mp4"]}}}
    assert _extract_video_url(detail, prefer_clean=True) == "https://b/clean.mp4"
    assert _extract_video_url(detail, prefer_clean=False) == "https://a/default.mp4"
    # 只有一个地址时两种取值都必须可用，不能越界
    single = {"video": {"play_addr": {"url_list": ["https://only.mp4"]}}}
    assert _extract_video_url(single, prefer_clean=True) == "https://only.mp4"
    assert _extract_video_url(single, prefer_clean=False) == "https://only.mp4"
    # 没有地址时返回 None 而不是抛异常
    assert _extract_video_url({"video": {}}, prefer_clean=True) is None


def test_watermark_setting_only_passed_to_douyin():
    """开关只能传给抖音解析器。

    B站 的 UP 主水印由投稿时烧录进所有清晰度版本，没有第二份文件可选；
    若把参数也传给 B站 解析器，会变成「关掉就有无水印」的虚假承诺。
    """

    class _Settings:
        def get(self, key, default=None):
            return True

        def request_timeout(self):
            return 20

    from app.services.parsers.registry import _parser_kwargs

    douyin_native = _parser_kwargs("douyin", _Settings(), "ck", 20, native=True)
    douyin_ytdlp = _parser_kwargs("douyin", _Settings(), "ck", 20)
    bilibili_native = _parser_kwargs("bilibili", _Settings(), "ck", 20, native=True)
    assert douyin_native["remove_watermark"] is True
    # yt-dlp 通道不读 play_addr，传了会 TypeError
    assert "remove_watermark" not in douyin_ytdlp
    assert "remove_watermark" not in bilibili_native


def test_media_type_video_name_does_not_promise_watermark_free():
    """媒体类型名不能写死「无水印」，否则 B站 素材会与实际不符。"""
    from app.core.constants import MEDIA_TYPE_NAMES, MediaType

    assert "无水印" not in MEDIA_TYPE_NAMES[MediaType.VIDEO]
