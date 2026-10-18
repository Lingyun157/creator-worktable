"""统一响应包装与分页工具。"""

from __future__ import annotations

import math
from typing import Any, Generic, Sequence, TypeVar

from fastapi import Request
from pydantic import BaseModel, Field

T = TypeVar("T")


class PageMeta(BaseModel):
    total: int = 0
    page: int = 1
    page_size: int = 20
    pages: int = 0


class Page(BaseModel, Generic[T]):
    items: list[T] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 20
    pages: int = 0
    facets: dict[str, Any] | None = None


def build_page(items: Sequence[Any], total: int, page: int, page_size: int, facets: dict[str, Any] | None = None) -> dict[str, Any]:
    pages = math.ceil(total / page_size) if page_size > 0 else 0
    data: dict[str, Any] = {
        "items": list(items),
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": pages,
    }
    if facets is not None:
        data["facets"] = facets
    return data


def _request_id(request: Request | None) -> str:
    if request is None:
        return "-"
    return getattr(request.state, "request_id", "-")


def ok(data: Any = None, message: str = "ok", request: Request | None = None) -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data, "request_id": _request_id(request)}


def created(data: Any = None, message: str = "ok", request: Request | None = None) -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data, "request_id": _request_id(request)}


def accepted(data: Any = None, message: str = "ok", request: Request | None = None) -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data, "request_id": _request_id(request)}
