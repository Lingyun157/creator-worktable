"""备份模型（docs/API.md 第十四章）。

- 14.1 POST /backups            -> BackupCreateIn / BackupCreatedOut
- 14.2 GET  /backups            -> 分页 items 元素为 BackupOut
- 14.3 GET  /backups/{id}       -> BackupOut
- 14.4 open-folder / 14.5 delete 复用 common.OpenFolderOut / DeletedOut
"""

from __future__ import annotations

from pydantic import Field, model_validator

from app.core.constants import BackupFormat, BackupScope, TaskStatus

from .common import IsoStr, IsoStrOpt, SchemaBase

__all__ = [
    "BackupCreateIn",
    "BackupOut",
    "BackupCreatedOut",
]


class BackupCreateIn(SchemaBase):
    """POST /api/v1/backups 请求体（14.1，异步任务）。

    - `scope=categories` 时 `category_ids` 不能为空
    - `scope=materials` 时 `material_ids` 不能为空
    """

    scope: BackupScope
    category_ids: list[int] = Field(default_factory=list)
    material_ids: list[int] = Field(default_factory=list)
    target_path: str | None = None
    format: BackupFormat = BackupFormat.ZIP
    include_meta: bool = True
    compress_level: int = Field(default=6, ge=0, le=9)
    skip_duplicate: bool = True

    @model_validator(mode="after")
    def _check_scope_ids(self) -> "BackupCreateIn":
        if self.scope == BackupScope.CATEGORIES and not self.category_ids:
            raise ValueError("scope=categories 时 category_ids 不能为空")
        if self.scope == BackupScope.MATERIALS and not self.material_ids:
            raise ValueError("scope=materials 时 material_ids 不能为空")
        return self


class BackupOut(SchemaBase):
    """备份记录（严格对齐 API.md 14.2）。`category_ids` 出参已解析为 int 列表。"""

    id: int
    task_id: str | None = None
    scope: BackupScope = BackupScope.ALL
    format: BackupFormat = BackupFormat.ZIP
    category_ids: list[int] = Field(default_factory=list)
    target_path: str | None = None
    file_count: int = 0
    total_size: int = 0
    compressed_size: int = 0
    status: TaskStatus = TaskStatus.PENDING
    error_message: str | None = None
    is_mock: bool = False
    created_at: IsoStr
    finished_at: IsoStrOpt = None


class BackupCreatedOut(SchemaBase):
    """14.1 响应 data。"""

    task_id: str
    backup_id: int
    status: TaskStatus = TaskStatus.QUEUED
    estimated_files: int = 0
    estimated_size: int = 0
