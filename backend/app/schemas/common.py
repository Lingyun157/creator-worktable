"""通用请求 / 响应模型。

对应 docs/API.md：
- 1.1 统一响应体（本模块只描述其中 `data` 的通用结构）
- 7.6 / 9.10 打开文件夹、复制路径出参
- 7.8 / 7.9 / 9.4 / 11.5 / 14.5 通用删除结果出参
- 9.10 GET /materials/{id}/path 路径信息出参
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

__all__ = [
    "SchemaBase",
    "IsoStr",
    "IsoStrOpt",
    "DeleteResultIn",
    "DeletedOut",
    "BatchDeleteOut",
    "OpenFolderOut",
    "CopyPathOut",
    "PathInfoOut",
    "OkOut",
    "CountOut",
]


def _to_iso_string(value: Any) -> Any:
    """把 `datetime` / `date` 统一转成 API.md 1.5 约定的 ISO 本地时间字符串。

    出参字段一律声明为 `str`，但允许直接由 ORM 对象（`from_attributes`）构造，
    因此这里做一次前置转换：`2026-10-03T14:22:31` / `2026-10-03`。
    """
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%dT%H:%M:%S")
    if isinstance(value, date):
        return value.strftime("%Y-%m-%d")
    return value


# 时间类出参字段专用注解：声明为 str，同时兼容 datetime/date 入参
IsoStr = Annotated[str, BeforeValidator(_to_iso_string)]
IsoStrOpt = Annotated[str | None, BeforeValidator(_to_iso_string)]


class SchemaBase(BaseModel):
    """全部 Schema 的公共基类。

    `from_attributes=True`：允许直接由 ORM 对象或任意具有同名属性的对象构造，
    后端统一用 `Model.model_validate(orm_obj)` 出参。
    """

    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class DeleteResultIn(SchemaBase):
    """通用批量删除请求体（7.9 / 12.5 等）。`delete_file=true` 时同时删除本地文件。"""

    ids: list[int] = Field(default_factory=list, max_length=500, description="要删除的记录 ID，最多 500 条")
    delete_file: bool = Field(default=False, description="是否同时删除本地文件")


class DeletedOut(SchemaBase):
    """单条删除结果（7.8 / 9.4 / 12.5 / 14.5）。"""

    deleted: bool
    file_deleted: bool = False


class BatchDeleteOut(SchemaBase):
    """批量删除结果（7.9）。"""

    deleted_count: int
    file_deleted_count: int = 0


class OpenFolderOut(SchemaBase):
    """在系统文件管理器中定位文件（7.6 / 9.10 / 14.4）。"""

    opened: bool
    path: str


class CopyPathOut(SchemaBase):
    """复制路径到系统剪贴板（9.10）。"""

    copied: bool
    path: str


class PathInfoOut(SchemaBase):
    """素材绝对路径信息（9.10 GET /materials/{id}/path）。"""

    id: int | None = None
    file_path: str
    exists: bool
    size: int = 0


class OkOut(SchemaBase):
    """无业务数据的成功应答。"""

    ok: bool = True


class CountOut(SchemaBase):
    """通用计数出参（如 8.5 清理任务返回的 deleted_count 之外的简单计数）。"""

    count: int
