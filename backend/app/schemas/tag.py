"""标签模型（docs/API.md 第十二章）。

- 4.6 Tag 数据结构            -> TagOut
- 12.1 GET  /tags             -> 分页 items 元素为 TagOut
- 12.2 GET  /tags/hot         -> AuthorListOut 类似的 items（复用 TagOut）
- 12.3 POST /tags             -> TagCreateIn
- 12.4 PUT  /tags/{id}        -> TagUpdateIn
- 12.5 DELETE /tags/{id}      -> TagDeletedOut
- 12.6 POST /tags/merge       -> TagMergeIn / TagMergeOut
"""

from __future__ import annotations

from pydantic import Field

from .common import IsoStrOpt, SchemaBase

__all__ = [
    "TagOut",
    "TagCreateIn",
    "TagUpdateIn",
    "TagMergeIn",
    "TagMergeOut",
    "TagDeletedOut",
]


class TagOut(SchemaBase):
    """标签对象（严格对齐 API.md 4.6）。"""

    id: int
    name: str
    color: str = "#4C8DFF"
    use_count: int = 0
    created_at: IsoStrOpt = None


class TagCreateIn(SchemaBase):
    """POST /api/v1/tags 请求体（名称 1~20，不区分大小写唯一）。"""

    name: str = Field(min_length=1, max_length=20)
    color: str | None = None


class TagUpdateIn(SchemaBase):
    """PUT /api/v1/tags/{id} 请求体。"""

    name: str | None = Field(default=None, min_length=1, max_length=20)
    color: str | None = None


class TagMergeIn(SchemaBase):
    """POST /api/v1/tags/merge 请求体。"""

    source_ids: list[int] = Field(min_length=1)
    target_id: int


class TagMergeOut(SchemaBase):
    """12.6 响应 data。"""

    merged: int = 0
    moved_bindings: int = 0
    target_id: int


class TagDeletedOut(SchemaBase):
    """12.5 响应 data。"""

    deleted: bool
    unbound_count: int = 0
