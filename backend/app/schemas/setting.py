"""设置模型（docs/API.md 第十五章）。

- 15.1 GET  /settings               -> 出参为全量设置字典（键名见下文）
- 15.2 PUT  /settings               -> SettingsUpdateIn（任意键的扁平字典）
- 15.3 POST /settings/reset         -> SettingsResetIn
- 15.4 POST /settings/storage/validate -> StorageValidateIn / StorageValidateOut
- 15.5 GET  /settings/storage/stats -> StorageStatsOut / DiskOut / CategoryUsageOut
- 15.6 POST /settings/cleanup       -> CleanupIn / CleanupOut / CleanupItemOut
- 15.7 GET  /settings/naming-preview-> NamingPreviewOut

15.2 请求体是**扁平字典**（键即设置项名），因此 SettingsUpdateIn 为
`RootModel[dict[str, Any]]`，路由里取 `payload.root` 交给 SettingsService 校验。

键名参考（详见 API.md 附录「设置项字典」与 app/services/settings_service.py 的 SETTING_DEFAULTS）：
    storage.download_dir / storage.organize_by_platform / storage.category_subdir / storage.temp_dir
    download.default_quality / download.default_media_type / download.max_concurrent / download.retry_times
    download.retry_delay / download.timeout / download.naming_template / download.auto_add_to_library
    download.remove_watermark / download.user_agent / download.cookie_bilibili / download.cookie_douyin
    library.default_category_id / library.auto_scan_on_start
    tools.ffmpeg_path / tools.yt_dlp_path / tools.output_dir / tools.hardware_accel / tools.subtitle_model
    backup.default_target / backup.format
    system.theme / system.skin / system.language / system.auto_check_update / system.update_url / system.keep_task_days
    compliance.disclaimer_accepted / compliance.disclaimer_version
出参另含只读的 `_meta`（updated_at / customized）。
"""

from __future__ import annotations

from typing import Any

from pydantic import Field, RootModel

from .common import SchemaBase

__all__ = [
    "SettingsUpdateIn",
    "SettingsResetIn",
    "StorageValidateIn",
    "StorageValidateOut",
    "DiskOut",
    "CategoryUsageOut",
    "StorageStatsOut",
    "CleanupIn",
    "CleanupItemOut",
    "CleanupOut",
    "NamingPreviewOut",
]


class SettingsUpdateIn(RootModel[dict[str, Any]]):
    """PUT /api/v1/settings 请求体：键名 -> 值 的扁平字典。

    值为 `null` 表示恢复该键默认值；未知键、范围越界、路径不可写由
    `SettingsService.update()` 抛 10001 / 70001。
    """

    root: dict[str, Any] = Field(default_factory=dict, description="设置项键值对，键名见模块 docstring")

    def to_dict(self) -> dict[str, Any]:
        """便捷取出字典本体，等价于 `payload.root`。"""
        return dict(self.root)


class SettingsResetIn(SchemaBase):
    """POST /api/v1/settings/reset 请求体；`keys` 为空表示全部重置。"""

    keys: list[str] = Field(default_factory=list)


class StorageValidateIn(SchemaBase):
    """POST /api/v1/settings/storage/validate 请求体。"""

    path: str = Field(min_length=1)
    create: bool = True


class StorageValidateOut(SchemaBase):
    """15.4 响应 data。"""

    path: str
    exists: bool
    created: bool = False
    writable: bool = False
    is_dir: bool = False
    free_space: int | None = None
    error: str | None = None


class DiskOut(SchemaBase):
    """磁盘容量信息。"""

    path: str
    total: int = 0
    used: int = 0
    free: int = 0
    usage_percent: float = 0.0


class CategoryUsageOut(SchemaBase):
    """按分类聚合的占用。"""

    id: int
    name: str = ""
    size: int = 0
    count: int = 0


class StorageStatsOut(SchemaBase):
    """15.5 GET /api/v1/settings/storage/stats 响应 data。"""

    download_dir: str
    library_size: int = 0
    library_count: int = 0
    temp_size: int = 0
    cache_size: int = 0
    disk: DiskOut
    by_category: list[CategoryUsageOut] = Field(default_factory=list)
    by_platform: dict[str, int] = Field(default_factory=dict)
    by_media_type: dict[str, int] = Field(default_factory=dict)


class CleanupIn(SchemaBase):
    """POST /api/v1/settings/cleanup 请求体（默认仅预演）。

    targets 可选值：`temp` / `cache` / `orphan_db` / `missing_files` / `duplicates` / `old_tasks`。
    """

    targets: list[str] = Field(default_factory=lambda: ["temp", "cache"])
    dry_run: bool = True


class CleanupItemOut(SchemaBase):
    """清理单项明细。"""

    target: str
    count: int = 0
    bytes: int = 0
    description: str = ""


class CleanupOut(SchemaBase):
    """15.6 响应 data。"""

    dry_run: bool = True
    total_count: int = 0
    total_bytes: int = 0
    items: list[CleanupItemOut] = Field(default_factory=list)


class NamingPreviewOut(SchemaBase):
    """15.7 GET /api/v1/settings/naming-preview 响应 data。"""

    template: str
    filename: str = ""
    valid: bool = True
    unknown_placeholders: list[str] = Field(default_factory=list)
    illegal_chars_removed: list[str] = Field(default_factory=list)
