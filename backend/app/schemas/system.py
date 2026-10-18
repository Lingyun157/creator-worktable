"""系统与合规模型（docs/API.md 第五章）。

- 5.1 GET  /system/health      -> HealthOut / DependencyOut / DbInfoOut
- 5.2 GET  /system/version     -> VersionOut
- 5.3 GET  /system/check-update-> UpdateInfoOut
- 5.4 GET  /system/disclaimer  -> DisclaimerOut
- 5.5 POST /system/disclaimer/accept -> DisclaimerAcceptIn（出参为 Disclaimer 部分字段）
"""

from __future__ import annotations

from pydantic import Field

from .common import IsoStrOpt, SchemaBase

__all__ = [
    "DependencyOut",
    "DbInfoOut",
    "HealthOut",
    "VersionOut",
    "UpdateInfoOut",
    "DisclaimerOut",
    "DisclaimerAcceptIn",
    "PickPathIn",
]


class DependencyOut(SchemaBase):
    """外部依赖探测结果（yt-dlp / ffmpeg / redis）。"""

    key: str = Field(description="依赖标识，如 yt_dlp / ffmpeg / redis")
    name: str = Field(description="展示名")
    available: bool
    version: str | None = None
    path: str | None = None
    required: bool = False
    hint: str = ""


class DbInfoOut(SchemaBase):
    """SQLite 数据库信息。"""

    path: str
    size: int = 0
    alembic_version: str | None = None


class HealthOut(SchemaBase):
    """GET /api/v1/system/health 响应 data。"""

    status: str = "ok"
    version: str = "1.0.0"
    uptime: float = 0.0
    mock_mode: bool = False
    dependencies: list[DependencyOut] = Field(default_factory=list)
    task_broker: str = "celery"
    db: DbInfoOut


class VersionOut(SchemaBase):
    """GET /api/v1/system/version 响应 data。"""

    version: str
    build: str = ""
    python: str = ""
    platform: str = ""


class UpdateInfoOut(SchemaBase):
    """GET /api/v1/system/check-update 响应 data（结果缓存 6 小时）。"""

    current_version: str
    latest_version: str = ""
    has_update: bool = False
    release_notes: str = ""
    download_url: str | None = None
    published_at: IsoStrOpt = None
    checked_at: IsoStrOpt = None


class DisclaimerOut(SchemaBase):
    """GET /api/v1/system/disclaimer 响应 data。"""

    version: str
    title: str
    content: str
    accepted: bool = False
    accepted_at: IsoStrOpt = None


class DisclaimerAcceptIn(SchemaBase):
    """POST /api/v1/system/disclaimer/accept 请求体。"""

    version: str = Field(min_length=1, max_length=20)
    accepted: bool = True


class PickPathIn(SchemaBase):
    """POST /api/v1/system/pick-path 请求体。"""

    initial_dir: str | None = None
    mode: str = Field(default="directory", description="directory / file / files")
