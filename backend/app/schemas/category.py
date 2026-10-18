"""分类模型（docs/API.md 第十一章）。

- 4.5 Category 数据结构      -> CategoryOut（递归 tree，需 model_rebuild()）
- 11.1 GET  /categories      -> CategoryListOut
- 11.2 POST /categories      -> CategoryCreateIn
- 11.4 PUT  /categories/{id} -> CategoryUpdateIn
- 11.5 DELETE /categories/{id} -> CategoryDeletedOut
- 11.6 POST /categories/reorder -> CategoryReorderIn / CategoryReorderItemIn
"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = [
    "CategoryOut",
    "CategoryCreateIn",
    "CategoryUpdateIn",
    "CategoryReorderItemIn",
    "CategoryReorderIn",
    "CategoryListOut",
    "CategoryDeletedOut",
]


class CategoryOut(SchemaBase):
    """分类对象（严格对齐 API.md 4.5），`children` 递归嵌套三级。"""

    id: int
    name: str
    slug: str | None = None
    parent_id: int | None = None
    color: str = "#4C8DFF"
    icon: str = "folder"
    is_system: bool = False
    sort_order: int = 0
    material_count: int = 0
    total_count: int = 0
    children: list["CategoryOut"] = Field(default_factory=list)


class CategoryCreateIn(SchemaBase):
    """POST /api/v1/categories 请求体（11.2）。"""

    name: str = Field(min_length=1, max_length=50)
    parent_id: int | None = None
    color: str | None = None
    icon: str | None = None
    sort_order: int = 0


class CategoryUpdateIn(SchemaBase):
    """PUT /api/v1/categories/{id} 请求体（11.4，全量覆盖语义，字段可选）。"""

    name: str | None = Field(default=None, min_length=1, max_length=50)
    parent_id: int | None = None
    color: str | None = None
    icon: str | None = None
    sort_order: int | None = None


class CategoryReorderItemIn(SchemaBase):
    """拖拽排序单条（11.6）。"""

    id: int
    parent_id: int | None = None
    sort_order: int = 0


class CategoryReorderIn(SchemaBase):
    """POST /api/v1/categories/reorder 请求体。"""

    items: list[CategoryReorderItemIn] = Field(default_factory=list)


class CategoryListOut(SchemaBase):
    """11.1 响应 data；`tree=false` 时 items 为扁平列表。"""

    items: list[CategoryOut] = Field(default_factory=list)
    total: int = 0


class CategoryDeletedOut(SchemaBase):
    """11.5 响应 data。"""

    deleted: bool
    moved_count: int = 0
    deleted_children: int = 0


CategoryOut.model_rebuild()
