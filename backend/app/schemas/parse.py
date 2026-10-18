"""链接解析模型（docs/API.md 第六章）。

- 6.1 GET  /parse/platforms -> PlatformsOut / PlatformOptionOut / MediaTypeOptionOut
- 6.2 POST /parse           -> ParseIn（响应 data 为 4.1 ParseResult，本模块只覆盖请求与批量包装）
- 6.3 POST /parse/batch     -> BatchParseIn / BatchParseOut / BatchParseItemOut / ParseErrorOut
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, field_validator

from app.core.constants import MediaType, Platform

from .common import SchemaBase

__all__ = [
    "ParseIn",
    "BatchParseIn",
    "ParseErrorOut",
    "BatchParseItemOut",
    "BatchParseOut",
    "PlatformOptionOut",
    "MediaTypeOptionOut",
    "PlatformsOut",
]


class ParseIn(SchemaBase):
    """POST /api/v1/parse 请求体（长度 8~2048，自动展开短链）。"""

    url: str = Field(min_length=8, max_length=2048, description="视频/合集/分P/短链地址")
    expand_collection: bool = Field(default=True, description="合集是否展开全部子项")
    force_refresh: bool = Field(default=False, description="忽略 5 分钟解析缓存")

    @field_validator("url")
    @classmethod
    def _strip_url(cls, v: str) -> str:
        return v.strip()


class BatchParseIn(SchemaBase):
    """POST /api/v1/parse/batch 请求体，单次最多 50 条。"""

    urls: list[str] = Field(min_length=1, max_length=50)
    expand_collection: bool = False


class ParseErrorOut(SchemaBase):
    """批量解析中单条的失败信息。"""

    code: int
    message: str


class BatchParseItemOut(SchemaBase):
    """批量解析中单条的结果（不因单条失败而整体失败）。"""

    url: str
    success: bool
    result: dict[str, Any] | None = None
    error: ParseErrorOut | None = None


class BatchParseOut(SchemaBase):
    """POST /api/v1/parse/batch 响应 data。"""

    total: int = 0
    success_count: int = 0
    failed_count: int = 0
    items: list[BatchParseItemOut] = Field(default_factory=list)


class PlatformOptionOut(SchemaBase):
    """平台选项卡片。"""

    code: Platform
    name: str
    icon: str = ""
    enabled: bool = True
    supported_content_types: list[str] = Field(default_factory=list)
    url_examples: list[str] = Field(default_factory=list)


class MediaTypeOptionOut(SchemaBase):
    """素材类型选项。"""

    code: MediaType
    name: str


class PlatformsOut(SchemaBase):
    """GET /api/v1/parse/platforms 响应 data。"""

    platforms: list[PlatformOptionOut] = Field(default_factory=list)
    media_types: list[MediaTypeOptionOut] = Field(default_factory=list)
