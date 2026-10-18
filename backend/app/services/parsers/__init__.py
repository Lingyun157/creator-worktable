"""解析器包：可插拔的平台解析实现。"""

from app.services.parsers.base import BaseParser, ParseItem, ParseQuality, ParseResult
from app.services.parsers.registry import (
    PLATFORM_META,
    build_mock_parser,
    build_parser,
    detect_platform,
    media_type_options,
    parse_with_fallback,
)

__all__ = [
    "BaseParser",
    "ParseItem",
    "ParseQuality",
    "ParseResult",
    "PLATFORM_META",
    "build_mock_parser",
    "build_parser",
    "detect_platform",
    "media_type_options",
    "parse_with_fallback",
]
