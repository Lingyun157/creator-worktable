"""解析器注册表：平台识别 + 解析器装配 + 依赖探测。

新增平台只需：写一个 BaseParser 子类 → 在此登记 → 在 constants.Platform 增加枚举。
"""

from __future__ import annotations

import logging
from typing import Any

from app.core.constants import MEDIA_TYPE_NAMES, ErrorCode, Platform
from app.core.errors import AppError
from app.services.parsers.base import BaseParser, ParseResult
from app.services.parsers.bilibili import BilibiliParser
from app.services.parsers.bilibili_api import BilibiliApiParser
from app.services.parsers.douyin import DouyinParser
from app.services.parsers.douyin_api import DouyinApiParser
from app.services.parsers.mock import MockParser
from app.services.parsers.ytdlp_parser import ParserUnavailable

logger = logging.getLogger(__name__)

# 平台元信息，供 GET /parse/platforms 使用
PLATFORM_META: list[dict[str, Any]] = [
    {
        "code": Platform.BILIBILI,
        "name": "B站",
        "icon": "bilibili",
        "enabled": True,
        "supported_content_types": ["video", "part", "collection", "user_post"],
        "url_examples": [
            "https://www.bilibili.com/video/BV1xx411c7mD",
            "https://b23.tv/xxxxx",
            "https://space.bilibili.com/12345678/video",
        ],
    },
    {
        "code": Platform.DOUYIN,
        "name": "抖音",
        "icon": "douyin",
        "enabled": True,
        "supported_content_types": ["video", "user_post"],
        "url_examples": [
            "https://v.douyin.com/xxxxx/",
            "https://www.douyin.com/video/7300000000000000000",
        ],
    },
]

# 平台 -> 解析器类（yt-dlp 通道）
PARSER_CLASSES: dict[str, type[BaseParser]] = {
    Platform.BILIBILI: BilibiliParser,
    Platform.DOUYIN: DouyinParser,
}

# 平台 -> 原生 API 解析器（优先于 yt-dlp 尝试）
NATIVE_PARSER_CLASSES: dict[str, type[BaseParser]] = {
    Platform.BILIBILI: BilibiliApiParser,
    Platform.DOUYIN: DouyinApiParser,
}


def detect_platform(url: str) -> str:
    """按 URL 识别平台，未命中抛 UNSUPPORTED_PLATFORM。"""
    for platform, cls in PARSER_CLASSES.items():
        for pattern in cls.url_patterns:
            import re

            if re.search(pattern, url, re.IGNORECASE):
                return platform
    raise AppError(ErrorCode.UNSUPPORTED_PLATFORM)


def _parser_kwargs(
    platform: str,
    settings: Any | None,
    cookies: str | None,
    timeout: int,
    *,
    native: bool = False,
) -> dict[str, Any]:
    """解析器构造参数。

    ``download.remove_watermark`` 只对**抖音原生通道**有意义：``play_addr.url_list``
    里同时存在干净地址与官方分发地址，可以按开关切换。yt-dlp 通道、B站 通道都没有
    对应能力（B站 的 UP 主水印由投稿时烧录进像素，只有一份文件），因此不传该参数，
    避免造成「关掉就能去水印」的虚假承诺。
    """
    kwargs: dict[str, Any] = {"cookies": cookies, "timeout": timeout}
    if native and platform == Platform.DOUYIN and settings is not None:
        kwargs["remove_watermark"] = bool(settings.get("download.remove_watermark", True))
    return kwargs


def build_parser(platform: str, settings: Any | None = None) -> BaseParser:
    """实例化真实解析器（不负责降级）。"""
    cls = PARSER_CLASSES.get(platform)
    if cls is None:
        raise AppError(ErrorCode.UNSUPPORTED_PLATFORM)

    cookies = None
    timeout = 30
    if settings is not None:
        if platform == Platform.BILIBILI:
            cookies = settings.get("download.cookie_bilibili")
        elif platform == Platform.DOUYIN:
            cookies = settings.get("download.cookie_douyin")
        timeout = settings.request_timeout()
    return cls(**_parser_kwargs(platform, settings, cookies, timeout))


def build_mock_parser(platform: str, reason: str = "", settings: Any | None = None) -> MockParser:
    real: BaseParser | None
    try:
        real = build_parser(platform, settings)
    except AppError:
        real = None
    return MockParser(platform, real_parser=real, reason=reason)


def parse_with_fallback(
    url: str,
    *,
    platform: str,
    expand_collection: bool = True,
    settings: Any | None = None,
) -> tuple[ParseResult, str | None]:
    """按「原生平台 API → yt-dlp → 模拟模式」的顺序解析。

    返回 (ParseResult, 降级原因)。原因非空表示处于模拟模式，内容为各通道的失败原因。
    """
    from app.core.config import config

    if config.mock_mode:
        mock = build_mock_parser(platform, "配置项 WORKTABLE_MOCK_MODE 已开启", settings)
        return mock.parse(url, expand_collection=expand_collection), "模拟模式已强制开启"

    reasons: list[str] = []
    cookies = _cookies_for(platform, settings)
    timeout = settings.request_timeout() if settings is not None else 15

    # ① 原生平台 API（更快、更稳，且 B站 无需 Cookie 即可拿到 720P 直链）
    native_cls = NATIVE_PARSER_CLASSES.get(platform)
    if native_cls is not None:
        try:
            native = native_cls(**_parser_kwargs(platform, settings, cookies, timeout, native=True))
            return native.parse(url, expand_collection=expand_collection), None
        except AppError:
            raise  # 内容不存在 / 无访问权限属确定结论，不必再试其他通道
        except Exception as exc:  # noqa: BLE001
            logger.debug("原生解析失败（%s）：%s", platform, exc)
            reasons.append(f"原生接口：{exc}")

    # ② yt-dlp
    try:
        parser = build_parser(platform, settings)
        return parser.parse(url, expand_collection=expand_collection), None
    except AppError:
        raise
    except ParserUnavailable as exc:
        reasons.append(str(exc))
    except Exception as exc:  # noqa: BLE001 - 平台规则变动导致的未知异常
        logger.debug("yt-dlp 解析失败（%s）：%s", platform, exc)
        reasons.append(f"yt-dlp：{exc}")

    # ③ 模拟模式
    reason = "；".join(r for r in reasons if r) or "平台接口不可达"
    mock = build_mock_parser(platform, reason, settings)
    return mock.parse(url, expand_collection=expand_collection), reason


def _cookies_for(platform: str, settings: Any | None) -> str | None:
    if settings is None:
        return None
    if platform == Platform.BILIBILI:
        return settings.get("download.cookie_bilibili")
    if platform == Platform.DOUYIN:
        return settings.get("download.cookie_douyin")
    return None


def media_type_options() -> list[dict[str, str]]:
    return [{"code": code, "name": name} for code, name in MEDIA_TYPE_NAMES.items()]
