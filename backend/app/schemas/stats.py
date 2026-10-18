"""首页统计模型（docs/API.md 第十六章）。

- 16.1 GET /stats/dashboard -> DashboardOut 及其子结构
- 16.2 GET /stats/trend     -> TrendOut / TrendItemOut
- 16.3 GET /stats/activity  -> ActivityOut / ActivityItemOut

`recent_tasks` / `recent_materials` 直接复用 4.3 Task 与 4.2 Material。
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.core.constants import MediaType, Platform

from .common import IsoStr, SchemaBase
from .material import MaterialOut
from .task import TaskOut

__all__ = [
    "DashboardMaterialsOut",
    "DashboardDownloadsOut",
    "DashboardTasksOut",
    "DashboardStorageOut",
    "PlatformStatOut",
    "MediaTypeStatOut",
    "DuplicatesBriefOut",
    "NoticeOut",
    "DashboardOut",
    "TrendItemOut",
    "TrendOut",
    "ActivityItemOut",
    "ActivityOut",
]


class DashboardMaterialsOut(SchemaBase):
    """首页「素材库」卡片。"""

    total: int = 0
    size: int = 0
    duration: float = 0.0
    today_added: int = 0


class DashboardDownloadsOut(SchemaBase):
    """首页「下载」卡片。"""

    total: int = 0
    today: int = 0
    success_rate: float = 0.0
    failed: int = 0


class DashboardTasksOut(SchemaBase):
    """首页「任务」卡片。"""

    active: int = 0
    queued: int = 0
    running: int = 0
    paused: int = 0
    failed: int = 0


class DashboardStorageOut(SchemaBase):
    """首页「存储」卡片。"""

    library_size: int = 0
    temp_size: int = 0
    disk_free: int = 0
    usage_percent: float = 0.0


class PlatformStatOut(SchemaBase):
    """按平台聚合的素材统计。"""

    platform: Platform
    count: int = 0
    size: int = 0


class MediaTypeStatOut(SchemaBase):
    """按素材类型聚合的统计。"""

    media_type: MediaType
    count: int = 0


class DuplicatesBriefOut(SchemaBase):
    """首页重复素材摘要。"""

    group_count: int = 0
    duplicate_count: int = 0
    wasted_bytes: int = 0


class NoticeOut(SchemaBase):
    """首页提示条（如重复素材提醒）。"""

    level: Literal["info", "warning", "error"] = "info"
    code: str = ""
    message: str = ""
    action: str | None = Field(default=None, description="前端跳转地址，如 /materials?only_duplicate=true")


class DashboardOut(SchemaBase):
    """16.1 GET /api/v1/stats/dashboard 响应 data。"""

    materials: DashboardMaterialsOut
    downloads: DashboardDownloadsOut
    tasks: DashboardTasksOut
    storage: DashboardStorageOut
    by_platform: list[PlatformStatOut] = Field(default_factory=list)
    by_media_type: list[MediaTypeStatOut] = Field(default_factory=list)
    recent_tasks: list[TaskOut] = Field(default_factory=list)
    recent_materials: list[MaterialOut] = Field(default_factory=list)
    duplicates: DuplicatesBriefOut
    missing_count: int = 0
    notices: list[NoticeOut] = Field(default_factory=list)


class TrendItemOut(SchemaBase):
    """16.2 趋势单日数据。"""

    date: IsoStr
    download_count: int = 0
    material_count: int = 0
    size: int = 0


class TrendOut(SchemaBase):
    """16.2 GET /api/v1/stats/trend 响应 data。"""

    metric: Literal["download", "material", "size"] = "download"
    days: int = 7
    items: list[TrendItemOut] = Field(default_factory=list)
    total: int = 0


class ActivityItemOut(SchemaBase):
    """16.3 操作动态单条。"""

    id: int
    action: str
    title: str = ""
    detail: str = ""
    target_type: str = ""
    target_id: int | None = None
    created_at: IsoStr


class ActivityOut(SchemaBase):
    """16.3 GET /api/v1/stats/activity 响应 data。"""

    items: list[ActivityItemOut] = Field(default_factory=list)
