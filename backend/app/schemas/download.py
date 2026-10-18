"""下载相关模型（docs/API.md 第七章）。

- 4.4 DownloadRecord 数据结构 -> DownloadRecordOut
- 7.1 POST /downloads         -> DownloadCreateIn / CollectionSelectIn / DownloadCreatedOut / DownloadTaskBriefOut
- 7.2 POST /downloads/batch   -> DownloadBatchIn / DownloadBatchItemIn / DownloadBatchDefaultsIn
- 7.5 POST /downloads/{id}/retry      -> DownloadRetryOut
- 7.7 POST /downloads/{id}/add-to-library -> AddToLibraryOut
- 7.10 GET /downloads/summary -> DownloadSummaryOut / PlatformCountOut
- 7.6 / 7.8 / 7.9 复用 common.OpenFolderOut / DeletedOut / BatchDeleteOut
"""

from __future__ import annotations

from pydantic import Field, model_validator

from app.core.constants import MediaType, Platform, QualityCode, TaskStatus, TaskType

from .common import IsoStr, IsoStrOpt, SchemaBase

__all__ = [
    "CollectionSelectIn",
    "DownloadCreateIn",
    "DownloadBatchDefaultsIn",
    "DownloadBatchItemIn",
    "DownloadBatchIn",
    "DownloadTaskBriefOut",
    "DownloadCreatedOut",
    "DownloadRecordOut",
    "DownloadRetryOut",
    "AddToLibraryOut",
    "PlatformCountOut",
    "DownloadSummaryOut",
]


class CollectionSelectIn(SchemaBase):
    """合集 / 分P 选择（7.1 请求体 `collection` 对象）。"""

    all: bool = Field(default=True, description="true 下载全部子项；false 时按 indexes 下载")
    indexes: list[int] = Field(default_factory=list, description="要下载的子项序号（1 起）")


class DownloadCreateIn(SchemaBase):
    """POST /api/v1/downloads 请求体（7.1）。`url` 与 `parse_token` 至少提供一个。"""

    url: str | None = Field(default=None, max_length=2048)
    parse_token: str | None = None
    media_type: MediaType = MediaType.VIDEO
    quality: QualityCode = QualityCode.ORIGINAL
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    save_dir: str | None = None
    naming_template: str | None = None
    collection: CollectionSelectIn | None = None
    auto_add_to_library: bool = True

    @model_validator(mode="after")
    def _require_source(self) -> "DownloadCreateIn":
        if not (self.url and self.url.strip()) and not (
            self.parse_token and self.parse_token.strip()
        ):
            raise ValueError("url 与 parse_token 至少需要一个")
        return self


class DownloadBatchDefaultsIn(SchemaBase):
    """7.2 批量下载的公共默认值，item 内同名字段优先。"""

    media_type: MediaType | None = None
    quality: QualityCode | None = None
    category_id: int | None = None
    auto_add_to_library: bool = True
    save_dir: str | None = None
    naming_template: str | None = None


class DownloadBatchItemIn(SchemaBase):
    """7.2 批量下载的单条明细。

    与 7.1 一致：`url` 与 `parse_token` 至少提供一个，item 内字段优先于 `defaults`。
    """

    url: str | None = Field(default=None, min_length=8, max_length=2048)
    parse_token: str | None = None
    media_type: MediaType | None = None
    quality: QualityCode | None = None
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    collection: CollectionSelectIn | None = None
    save_dir: str | None = None
    naming_template: str | None = None

    @model_validator(mode="after")
    def _check_source(self) -> "DownloadBatchItemIn":
        if not (self.url and self.url.strip()) and not (self.parse_token and self.parse_token.strip()):
            raise ValueError("url 与 parse_token 至少需要一个")
        return self


class DownloadBatchIn(SchemaBase):
    """POST /api/v1/downloads/batch 请求体，单次最多 100 条。"""

    items: list[DownloadBatchItemIn] = Field(min_length=1, max_length=100)
    defaults: DownloadBatchDefaultsIn = Field(default_factory=DownloadBatchDefaultsIn)


class DownloadTaskBriefOut(SchemaBase):
    """创建下载后的任务摘要条目（7.1 响应 `tasks` 元素）。"""

    id: str
    type: TaskType = TaskType.DOWNLOAD
    status: TaskStatus = TaskStatus.QUEUED
    title: str = ""
    ref_id: int | None = None


class DownloadCreatedOut(SchemaBase):
    """7.1 响应 data（HTTP 202）；合集下载时含 1 个父任务 + N 个子任务。"""

    task_ids: list[str] = Field(default_factory=list)
    tasks: list[DownloadTaskBriefOut] = Field(default_factory=list)
    total: int = 0
    queue_position: int = 0


class DownloadRecordOut(SchemaBase):
    """下载记录（严格对齐 API.md 4.4）。`quality` 为实际落地值，`requested_quality` 为请求值。"""

    id: int
    task_id: str | None = None
    url: str
    platform: Platform = Platform.LOCAL
    content_id: str = ""
    title: str = ""
    author: str = ""
    media_type: MediaType = MediaType.VIDEO
    quality: QualityCode = QualityCode.ORIGINAL
    requested_quality: QualityCode = QualityCode.ORIGINAL
    status: TaskStatus = TaskStatus.PENDING
    progress: float = 0.0
    file_path: str | None = None
    file_size: int = 0
    duration: float | None = None
    retry_count: int = 0
    error_code: int | None = None
    error_message: str | None = None
    material_id: int | None = None
    is_mock: bool = False
    created_at: IsoStr
    finished_at: IsoStrOpt = None


class DownloadRetryOut(SchemaBase):
    """7.5 重试下载响应 data。"""

    task_id: str
    status: TaskStatus = TaskStatus.QUEUED


class AddToLibraryOut(SchemaBase):
    """7.7 手动补录素材库响应 data。"""

    material_id: int


class PlatformCountOut(SchemaBase):
    """按平台聚合的下载统计条目。"""

    platform: Platform
    count: int = 0
    size: int = 0


class DownloadSummaryOut(SchemaBase):
    """7.10 GET /api/v1/downloads/summary 响应 data。"""

    total: int = 0
    success: int = 0
    failed: int = 0
    running: int = 0
    canceled: int = 0
    success_rate: float = 0.0
    total_size: int = 0
    by_platform: dict[str, int] = Field(default_factory=dict)
