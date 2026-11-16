"""素材库模型（docs/API.md 第九、十章）。

- 4.2 Material -> MaterialOut / MaterialTagOut
- 9.3 PATCH /materials/{id}       -> MaterialUpdateIn（需区分「未传」与「显式 null」）
- 9.5 POST /materials/batch       -> MaterialBatchIn / MaterialBatchOut / MaterialBatchFailedOut
- 9.6 POST /materials/import      -> MaterialImportIn / MaterialImportSubmittedOut
- 9.7 POST /materials/scan-dir    -> MaterialScanIn / ScanResultOut / ScanItemOut
- 9.10 快捷复用 / export-to-editor -> ExportToEditorIn / ExportToEditorOut
- 9.11 GET /materials/authors     -> AuthorOut / AuthorListOut
- 9.12 GET /materials/stats       -> MaterialStatsOut / TagCountOut
- 9.13 POST /materials/verify     -> MaterialVerifyIn / MaterialVerifyOut
- 10.2 GET /materials/duplicates  -> DuplicatesOut / DuplicateGroupOut / DuplicateMaterialOut
- 10.1 scan / 10.3 merge / 10.4 clean -> DuplicateScanIn / DuplicateMergeIn / DedupCleanIn 等
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.core.constants import MediaType, MaterialStatus, Platform, QualityCode

from .common import IsoStr, IsoStrOpt, PathInfoOut, SchemaBase

__all__ = [
    "MaterialTagOut",
    "MaterialOut",
    "MaterialUpdateIn",
    "MaterialBatchIn",
    "MaterialBatchFailedOut",
    "MaterialBatchOut",
    "MaterialImportIn",
    "MaterialImportSubmittedOut",
    "MaterialScanIn",
    "ScanItemOut",
    "ScanResultOut",
    "DuplicateMaterialOut",
    "DuplicateGroupOut",
    "DuplicatesOut",
    "DuplicateScanIn",
    "DuplicateScanSubmittedOut",
    "DuplicateMergeIn",
    "DuplicateMergeOut",
    "DedupCleanIn",
    "DedupCleanItemOut",
    "DedupCleanOut",
    "TagCountOut",
    "MaterialStatsOut",
    "AuthorOut",
    "AuthorListOut",
    "MaterialVerifyIn",
    "MaterialVerifyOut",
    "ExportToEditorIn",
    "ExportToEditorOut",
]


# ---------------------------------------------------------------- 素材本体


class MaterialTagOut(SchemaBase):
    """素材上绑定的标签（4.2 `tags` 元素）。"""

    id: int
    name: str
    color: str = "#4C8DFF"


class MaterialOut(SchemaBase):
    """素材对象（严格对齐 API.md 4.2）。时间字段一律为 ISO 字符串。"""

    id: int
    title: str
    author: str = ""
    platform: Platform = Platform.LOCAL
    media_type: MediaType = MediaType.VIDEO
    file_path: str
    file_name: str = ""
    file_size: int = 0
    ext: str = ""
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    quality: QualityCode = QualityCode.ORIGINAL
    cover_path: str | None = None
    cover_url: str | None = None
    category_id: int | None = None
    category_name: str | None = None
    tags: list[MaterialTagOut] = Field(default_factory=list)
    notes: str = ""
    source_url: str | None = None
    source_id: str | None = None
    fingerprint: str = ""
    status: MaterialStatus = MaterialStatus.READY
    is_duplicate: bool = False
    duplicate_group_id: str | None = None
    created_at: IsoStr
    updated_at: IsoStrOpt = None
    downloaded_at: IsoStrOpt = None


class MaterialUpdateIn(SchemaBase):
    """PATCH /api/v1/materials/{id} 请求体（9.3）。

    全部字段可省略；`category_id` 允许显式传 `null`（移出分类），
    因此路由里必须用 `provided_fields()`（或 `model_fields_set`）区分
    「未传」与「显式传 null」，不要用 `is not None` 判断。
    """

    title: str | None = Field(default=None, min_length=1, max_length=200)
    author: str | None = Field(default=None, min_length=1, max_length=100)
    category_id: int | None = None
    notes: str | None = Field(default=None, max_length=2000)
    tag_ids: list[int] | None = None
    tags: list[str] | None = None

    def provided_fields(self) -> set[str]:
        """返回请求体里**显式出现**的字段名集合（含显式传 null 的字段）。"""
        return set(self.model_fields_set)


# ---------------------------------------------------------------- 批量操作


class MaterialBatchIn(SchemaBase):
    """POST /api/v1/materials/batch 请求体（9.5），1~500 条素材。"""

    ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["add_tags", "remove_tags", "move_category", "delete"]
    tag_ids: list[int] | None = None
    category_id: int | None = None
    delete_file: bool = False


class MaterialBatchFailedOut(SchemaBase):
    """批量操作中单条失败明细。"""

    id: int
    reason: str


class MaterialBatchOut(SchemaBase):
    """9.5 响应 data。"""

    affected: int = 0
    failed: list[MaterialBatchFailedOut] = Field(default_factory=list)


# ---------------------------------------------------------------- 导入与扫描


class MaterialImportIn(SchemaBase):
    """POST /api/v1/materials/import 请求体（9.6），最多 200 条路径。"""

    paths: list[str] = Field(min_length=1, max_length=200)
    recursive: bool = True
    mode: Literal["copy", "move", "reference"] = "copy"
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    skip_duplicate: bool = True


class MaterialUploadImportIn(SchemaBase):
    """POST /api/v1/materials/import-uploads 请求体。

    文件先经统一拖放上传通道落到暂存区，再由这里登记进素材库。
    ``wait=true`` 时同步入库并直接返回 material_ids，供工具素材选择器
    「拖入即选中」使用；默认仍走后台任务，保持与目录导入一致的进度体验。
    """

    upload_ids: list[str] = Field(min_length=1, max_length=200)
    mode: Literal["copy", "move"] = "copy"
    category_id: int | None = None
    tags: list[str] = Field(default_factory=list)
    skip_duplicate: bool = True
    wait: bool = False


class MaterialImportSubmittedOut(SchemaBase):
    """9.6 响应 data（异步任务）。"""

    task_ids: list[str] = Field(default_factory=list)
    scanned: int = 0
    message: str = ""


class MaterialScanIn(SchemaBase):
    """POST /api/v1/materials/scan-dir 请求体（9.7）。"""

    path: str = Field(min_length=1)
    recursive: bool = True


class ScanItemOut(SchemaBase):
    """预扫描单条文件。"""

    path: str
    name: str
    size: int = 0
    ext: str = ""
    media_type: str | None = None
    supported: bool = True
    is_duplicate: bool = False
    duration: float | None = None


class ScanResultOut(SchemaBase):
    """9.7 响应 data；items 最多 500 条，超出时 truncated=true。"""

    path: str
    total_files: int = 0
    supported: int = 0
    unsupported: int = 0
    total_size: int = 0
    duplicated: int = 0
    items: list[ScanItemOut] = Field(default_factory=list)
    truncated: bool = False


# ---------------------------------------------------------------- 查重（第十章）


class DuplicateMaterialOut(SchemaBase):
    """10.2 分组内的素材条目。"""

    id: int
    title: str = ""
    file_path: str = ""
    file_size: int = 0
    width: int | None = None
    height: int | None = None
    quality: QualityCode = QualityCode.ORIGINAL
    created_at: IsoStrOpt = None
    recommended_keep: bool = False


class DuplicateGroupOut(SchemaBase):
    """10.2 响应 items 元素。"""

    group_id: str
    fingerprint: str = ""
    count: int = 0
    wasted_bytes: int = 0
    recommended_keep_id: int | None = None
    materials: list[DuplicateMaterialOut] = Field(default_factory=list)


class DuplicatesOut(SchemaBase):
    """10.2 GET /api/v1/materials/duplicates 响应 data。"""

    items: list[DuplicateGroupOut] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 20
    pages: int = 0
    total_wasted_bytes: int = 0


class DuplicateScanIn(SchemaBase):
    """10.1 POST /api/v1/materials/duplicates/scan 请求体。"""

    scope: Literal["all", "category", "ids"] = "all"
    category_id: int | None = None
    ids: list[int] = Field(default_factory=list)


class DuplicateScanSubmittedOut(SchemaBase):
    """10.1 响应 data。"""

    task_id: str
    status: str = "queued"


class DuplicateMergeIn(SchemaBase):
    """10.3 POST /api/v1/materials/duplicates/merge 请求体。"""

    keep_id: int
    remove_ids: list[int] = Field(min_length=1)
    delete_files: bool = False
    merge_tags: bool = True


class DuplicateMergeOut(SchemaBase):
    """10.3 响应 data。"""

    kept_id: int
    removed_count: int = 0
    freed_bytes: int = 0
    merged_tags: list[str] = Field(default_factory=list)


class DedupCleanIn(SchemaBase):
    """10.4 POST /api/v1/materials/dedup/clean 请求体（默认仅预演）。"""

    strategy: Literal["keep_largest", "keep_earliest", "keep_highest_quality"] = "keep_highest_quality"
    scope: Literal["all", "category", "ids"] = "all"
    category_id: int | None = None
    ids: list[int] = Field(default_factory=list)
    delete_files: bool = True
    dry_run: bool = True


class DedupCleanItemOut(SchemaBase):
    """一键清理的单组结果。"""

    keep_id: int
    remove_ids: list[int] = Field(default_factory=list)
    freed_bytes: int = 0


class DedupCleanOut(SchemaBase):
    """10.4 响应 data。"""

    dry_run: bool = True
    group_count: int = 0
    will_remove: int = 0
    will_free_bytes: int = 0
    items: list[DedupCleanItemOut] = Field(default_factory=list)


# ---------------------------------------------------------------- 统计 / 校验 / 复用


class TagCountOut(SchemaBase):
    """9.12 `top_tags` 元素。"""

    id: int
    name: str
    count: int = 0


class MaterialStatsOut(SchemaBase):
    """9.12 GET /api/v1/materials/stats 响应 data。"""

    total: int = 0
    total_size: int = 0
    total_duration: float = 0.0
    by_media_type: dict[str, int] = Field(default_factory=dict)
    by_platform: dict[str, int] = Field(default_factory=dict)
    by_quality: dict[str, int] = Field(default_factory=dict)
    duplicate_count: int = 0
    duplicate_wasted_bytes: int = 0
    missing_count: int = 0
    top_tags: list[TagCountOut] = Field(default_factory=list)


class AuthorOut(SchemaBase):
    """9.11 作者条目。"""

    name: str
    count: int = 0


class AuthorListOut(SchemaBase):
    """9.11 响应 data。"""

    items: list[AuthorOut] = Field(default_factory=list)


class MaterialVerifyIn(SchemaBase):
    """9.13 POST /api/v1/materials/verify 请求体（空表示全量）。"""

    ids: list[int] = Field(default_factory=list)


class MaterialVerifyOut(SchemaBase):
    """9.13 响应 data。"""

    checked: int = 0
    missing: list[PathInfoOut] = Field(default_factory=list)
    marked: int = 0


class ExportToEditorIn(SchemaBase):
    """9.10 POST /materials/{id}/export-to-editor 请求体。"""

    target: Literal["premiere", "jianying"]
    draft_name: str | None = None


class ExportToEditorOut(SchemaBase):
    """9.10 响应 data；Premiere 无法生成工程文件时 `fallback=true`。"""

    target: str
    draft_path: str | None = None
    imported: bool
    fallback: bool = False
    message: str = ""
