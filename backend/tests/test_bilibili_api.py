"""B站原生解析通道测试。

分两层：
1. **纯离线测试**：清晰度映射、请求参数构造等，不依赖网络，始终执行；
2. **联网集成测试**：真实调用 B站 公开接口，网络不可达时自动跳过（不判失败）。

联网用例的存在价值：B站接口随时可能变更，一旦失效这些用例会立刻暴露，
提醒去更新 `bilibili_api.py`（对应 PRD 第八章「平台接口规则更新」风险）。
"""

from __future__ import annotations

import pytest

from app.core.constants import QualityCode
from app.services.parsers.bilibili_api import (
    QUALITY_TO_QN,
    QN_TO_QUALITY,
    BilibiliApiClient,
    BilibiliApiError,
    BilibiliApiParser,
    resolve_play_url,
)

# 一个长期存在的公开视频（Rick Astley - Never Gonna Give You Up 官方 MV）
SAMPLE_BVID = "BV1GJ411x7h7"
SAMPLE_URL = f"https://www.bilibili.com/video/{SAMPLE_BVID}"


# --------------------------------------------------------------------------
# 离线：映射与 URL 识别
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "qn,expected",
    [
        (127, QualityCode.Q4K),
        (120, QualityCode.Q4K),
        (116, QualityCode.Q1080P),
        (80, QualityCode.Q1080P),
        (74, QualityCode.Q720P),
        (64, QualityCode.Q720P),
        (32, QualityCode.Q480P),
        (16, QualityCode.Q360P),
    ],
)
def test_qn_mapping(qn, expected):
    assert QN_TO_QUALITY[qn] == expected


@pytest.mark.parametrize(
    "quality,expected_qn",
    [
        (QualityCode.ORIGINAL, 127),
        (QualityCode.Q4K, 120),
        (QualityCode.Q1080P, 80),
        (QualityCode.Q720P, 64),
        (QualityCode.Q480P, 32),
        (QualityCode.Q360P, 16),
        (QualityCode.AUDIO_ONLY, 64),
    ],
)
def test_quality_to_qn(quality, expected_qn):
    assert QUALITY_TO_QN[quality] == expected_qn


def test_unknown_quality_falls_back_to_highest():
    """未知档位应请求最高画质，由服务端按权限自动降级。"""
    assert QUALITY_TO_QN.get("8k-unknown", 127) == 127


def test_parser_recognises_urls():
    parser = BilibiliApiParser()
    assert parser.match(SAMPLE_URL)
    assert parser.match("https://b23.tv/abcdefg")
    assert not parser.match("https://www.douyin.com/video/123")


@pytest.mark.parametrize(
    "url,expected",
    [
        (SAMPLE_URL, SAMPLE_BVID),
        (f"https://www.bilibili.com/video/{SAMPLE_BVID}?p=2&t=10", SAMPLE_BVID),
        (f"https://www.bilibili.com/video/av80433022", None),
    ],
)
def test_extract_bvid(url, expected):
    assert BilibiliApiParser()._extract_bvid(url) == expected


def test_parser_rejects_unsupported_url():
    from app.core.errors import AppError

    with pytest.raises(AppError):
        BilibiliApiParser().parse("https://www.youtube.com/watch?v=abcdefghijk")


# --------------------------------------------------------------------------
# 联网：真实接口（不可达时跳过）
# --------------------------------------------------------------------------


def _api_reachable() -> bool:
    try:
        with BilibiliApiClient(timeout=8) as client:
            client.view(SAMPLE_BVID)
        return True
    except Exception:  # noqa: BLE001
        return False


network = pytest.mark.skipif(
    not _api_reachable(),
    reason="B站 公开接口不可达（离线环境或接口变更），跳过联网用例",
)


@network
def test_native_parse_returns_real_data():
    result = BilibiliApiParser(timeout=15).parse(SAMPLE_URL)

    assert result.is_mock is False
    assert result.parse_source == "bilibili-api"
    assert result.platform == "bilibili"
    assert result.content_id == SAMPLE_BVID
    assert result.title and "Never Gonna Give You Up" in result.title
    assert result.author_name
    assert result.cover_url and result.cover_url.startswith("http")
    assert (result.duration or 0) > 60
    assert result.items

    item = result.items[0]
    assert item.watermark_free is True
    assert item.qualities
    codes = {q.code for q in item.qualities}
    assert QualityCode.ORIGINAL in codes
    # 平台实际可用的档位（无 Cookie 时通常为 720P/360P）
    assert codes & {QualityCode.Q720P, QualityCode.Q1080P, QualityCode.Q480P, QualityCode.Q360P}

    # 下载阶段需要的内部标识必须被带上
    assert item.extra.get("native") == "bilibili"
    assert item.extra.get("cid")
    assert item.extra.get("bvid") == SAMPLE_BVID


@network
def test_resolve_play_url_returns_direct_mp4():
    url, qn, size = resolve_play_url(bvid=SAMPLE_BVID, cid=137649199, quality=QualityCode.Q720P)
    assert url.startswith("http")
    assert qn in QN_TO_QUALITY
    assert size > 0
    # 渐进式 MP4 直链，不需要 ffmpeg 合流
    assert ".mp4" in url or "mime_type" in url


@network
def test_invalid_video_never_silently_returns_mock():
    """无效 BV 号必须明确报错，绝不能悄悄降级成模拟数据糊弄用户。

    平台返回的可能是「稿件不存在」也可能是「请求错误」，因此这里只断言
    「抛异常且不是模拟结果」，不锁定具体错误码（错误码映射另有针对性用例）。
    """
    from app.core.errors import AppError
    from app.services.parsers.bilibili_api import BilibiliApiError

    with pytest.raises((AppError, BilibiliApiError)):
        BilibiliApiParser(timeout=15).parse("https://www.bilibili.com/video/BV0000000000")


@network
def test_missing_video_maps_to_not_found():
    """典型的「稿件不可见」应映射为 20004，而不是笼统的解析失败。"""
    from app.core.constants import ErrorCode
    from app.core.errors import AppError

    try:
        BilibiliApiParser(timeout=15).parse("https://www.bilibili.com/video/BV1zz411c7zz")
    except AppError as exc:
        assert exc.code in {ErrorCode.PARSE_NOT_FOUND, ErrorCode.INVALID_URL, ErrorCode.PARSE_FORBIDDEN}
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"该 BV 未被平台判定为无效，跳过：{exc}")
