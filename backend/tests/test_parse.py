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


# --------------------------------------------------------------------------
# 抖音清晰度：必须按分辨率选档，且直链必须是绑定档位的 CDN 地址
# --------------------------------------------------------------------------


def _douyin_detail() -> dict:
    """模拟真实 detail：1080P 的码率反而低于 720P，且顶层 play_addr 是低清。"""
    return {
        "video": {
            "play_addr": {
                "width": 1024,
                "height": 576,
                "url_list": [
                    "https://v11-weba.douyinvod.com/default_576.mp4",
                    "https://www.douyin.com/aweme/v1/play/?line=0&file_id=default",
                ],
            },
            "bit_rate": [
                {"bit_rate": 1070323, "play_addr": {"width": 1280, "height": 720, "url_list": [
                    "https://v11-weba.douyinvod.com/720.mp4",
                    "https://v26-web.douyinvod.com/720_clean.mp4",
                    "https://www.douyin.com/aweme/v1/play/?line=0&file_id=720",
                ]}},
                {"bit_rate": 656459, "play_addr": {"width": 1920, "height": 1080, "url_list": [
                    "https://v11-weba.douyinvod.com/1080.mp4",
                    "https://v26-web.douyinvod.com/1080_clean.mp4",
                    "https://www.douyin.com/aweme/v1/play/?line=0&file_id=1080",
                ]}},
                {"bit_rate": 1232466, "play_addr": {"width": 2560, "height": 1440, "url_list": [
                    "https://v26-web.douyinvod.com/1440_clean.mp4",
                    "https://www.douyin.com/aweme/v1/play/?line=0&file_id=1440",
                ]}},
            ],
        }
    }


def test_douyin_rates_sorted_by_height_not_bitrate():
    """码率排序会把 720P 当成最高档（1080P 用了更高效编码，码率更低）。"""
    from app.services.parsers.douyin_api import _ranked_rates

    rates = _ranked_rates(_douyin_detail())
    assert [r["height"] for r in rates] == [1440, 1080, 720]
    assert rates[1]["bit_rate"] < rates[2]["bit_rate"]


def test_douyin_prefers_cdn_over_default_play_endpoint():
    """aweme/v1/play/?line=0 会强制下发默认低清流，必须优先 CDN 直链。"""
    from app.services.parsers.douyin_api import _ranked_rates

    rates = _ranked_rates(_douyin_detail())
    for rate in rates:
        assert "douyinvod.com" in rate["url"]
        assert "aweme/v1/play/" not in rate["url"]


def test_douyin_quality_urls_map_to_matching_resolution():
    """选 1080P 必须拿到 1080P 档，而不是顶层 play_addr 的 576P。"""
    from app.core.constants import QualityCode
    from app.services.parsers.douyin_api import _build_quality_urls, _ranked_rates

    urls = _build_quality_urls(_ranked_rates(_douyin_detail()))
    assert urls[QualityCode.Q1080P] == "https://v26-web.douyinvod.com/1080_clean.mp4"
    assert urls[QualityCode.Q720P] == "https://v26-web.douyinvod.com/720_clean.mp4"
    assert urls[QualityCode.ORIGINAL] == "https://v26-web.douyinvod.com/1440_clean.mp4"
    # 480P/360P 没有对应档位时回退最低档，不能缺 URL
    assert urls[QualityCode.Q480P] == urls[QualityCode.Q360P]


def test_douyin_quality_labels_match_actual_download():
    """UI 标签必须与 quality_urls 实际指向的档位一致。"""
    from app.core.constants import QualityCode
    from app.services.parsers.douyin_api import (
        _build_qualities,
        _build_quality_urls,
        _ranked_rates,
    )

    rates = _ranked_rates(_douyin_detail())
    urls = _build_quality_urls(rates)
    labels = {q.code: q.label for q in _build_qualities(rates)}
    assert labels[QualityCode.Q1080P] == "1080P"
    assert urls[QualityCode.Q1080P].endswith("1080_clean.mp4")
    assert labels[QualityCode.Q720P] == "720P"
    assert QualityCode.ORIGINAL in labels


def test_douyin_build_result_exposes_quality_urls():
    """解析结果必须把各档直链带进 extra，且 direct_url 默认是最高档。"""
    from app.core.constants import QualityCode
    from app.services.parsers.douyin_api import DouyinApiParser

    parser = DouyinApiParser(cookies="", remove_watermark=True)
    result = parser._build_result("https://www.douyin.com/video/123", _douyin_detail())  # noqa: SLF001
    extra = result.items[0].extra
    assert extra["quality_urls"][QualityCode.Q1080P].endswith("1080_clean.mp4")
    assert extra["direct_url"] == extra["quality_urls"][QualityCode.ORIGINAL]
    assert "default" not in extra["direct_url"]
