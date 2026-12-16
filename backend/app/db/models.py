"""SQLAlchemy 2.0 ORM 模型定义。

表结构对应 docs/API.md 第四章数据模型：
materials / categories / tags / material_tags / download_records / tasks /
backups / settings / activity_logs
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _now() -> datetime:
    return datetime.now()


# 素材 <-> 标签 多对多
material_tags = Table(
    "material_tags",
    Base.metadata,
    Column("material_id", ForeignKey("materials.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class Category(Base):
    """素材分类，支持三级树。"""

    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True
    )
    color: Mapped[str] = mapped_column(String(20), default="#4C8DFF")
    icon: Mapped[str] = mapped_column(String(50), default="folder")
    is_system: Mapped[bool] = mapped_column(Boolean, default=False)
    is_virtual: Mapped[bool] = mapped_column(Boolean, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    children: Mapped[list["Category"]] = relationship(
        "Category", back_populates="parent", cascade="all, delete-orphan", lazy="selectin"
    )
    parent: Mapped["Category | None"] = relationship(
        "Category", back_populates="children", remote_side=[id], lazy="joined"
    )
    materials: Mapped[list["Material"]] = relationship("Material", back_populates="category")

    __table_args__ = (
        UniqueConstraint("parent_id", "name", name="uq_category_parent_name"),
        Index("ix_categories_sort", "sort_order"),
    )


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    color: Mapped[str] = mapped_column(String(20), default="#4C8DFF")
    use_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    materials: Mapped[list["Material"]] = relationship(
        secondary=material_tags, back_populates="tags"
    )


class Material(Base):
    """素材库主表。"""

    __tablename__ = "materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    author: Mapped[str] = mapped_column(String(150), default="", index=True)
    platform: Mapped[str] = mapped_column(String(20), default="local", index=True)
    media_type: Mapped[str] = mapped_column(String(20), default="video", index=True)

    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), default="")
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    ext: Mapped[str] = mapped_column(String(20), default="")
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality: Mapped[str] = mapped_column(String(20), default="original", index=True)

    cover_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True
    )
    notes: Mapped[str] = mapped_column(Text, default="")

    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    fingerprint: Mapped[str] = mapped_column(String(32), default="", index=True)
    status: Mapped[str] = mapped_column(String(20), default="ready", index=True)
    import_mode: Mapped[str] = mapped_column(String(20), default="copy")

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)
    downloaded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    category: Mapped["Category | None"] = relationship("Category", back_populates="materials", lazy="joined")
    tags: Mapped[list["Tag"]] = relationship(
        secondary=material_tags, back_populates="materials", lazy="selectin"
    )

    __table_args__ = (
        Index("ix_materials_platform_type", "platform", "media_type"),
        Index("ix_materials_size", "file_size"),
    )


class DownloadRecord(Base):
    """下载历史记录。"""

    __tablename__ = "download_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(String(20), default="", index=True)
    content_id: Mapped[str] = mapped_column(String(120), default="")
    title: Mapped[str] = mapped_column(String(255), default="")
    author: Mapped[str] = mapped_column(String(150), default="")

    media_type: Mapped[str] = mapped_column(String(20), default="video", index=True)
    quality: Mapped[str] = mapped_column(String(20), default="")
    requested_quality: Mapped[str] = mapped_column(String(20), default="")

    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    duration: Mapped[float | None] = mapped_column(Float, nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    material_id: Mapped[int | None] = mapped_column(
        ForeignKey("materials.id", ondelete="SET NULL"), nullable=True
    )
    category_id: Mapped[int | None] = mapped_column(
        ForeignKey("categories.id", ondelete="SET NULL"), nullable=True
    )
    tag_names: Mapped[str] = mapped_column(Text, default="")  # JSON 数组字符串
    params: Mapped[str] = mapped_column(Text, default="{}")  # 原始请求参数，用于重试
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Task(Base):
    """统一任务表：下载/导入/转换/截取/分离/压缩/字幕/裁剪/备份/查重。"""

    __tablename__ = "tasks"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    type: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    title: Mapped[str] = mapped_column(String(255), default="")

    params: Mapped[str] = mapped_column(Text, default="{}")
    result: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)

    speed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    downloaded_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    eta: Mapped[float | None] = mapped_column(Float, nullable=True)

    material_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("materials.id", ondelete="SET NULL"), nullable=True
    )
    ref_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    parent_task_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    celery_id: Mapped[str | None] = mapped_column(String(60), nullable=True)

    # 控制标志：pause / cancel 请求由 API 进程写入，worker 轮询感知
    control_flag: Mapped[str | None] = mapped_column(String(20), nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Backup(Base):
    __tablename__ = "backups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    task_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True, index=True
    )
    scope: Mapped[str] = mapped_column(String(20), default="all")
    format: Mapped[str] = mapped_column(String(20), default="zip")
    category_ids: Mapped[str] = mapped_column(Text, default="[]")
    target_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    total_size: Mapped[int] = mapped_column(BigInteger, default=0)
    compressed_size: Mapped[int] = mapped_column(BigInteger, default=0)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Setting(Base):
    """用户设置 KV 表。"""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="null")  # JSON 序列化
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)


class ActivityLog(Base):
    """操作动态，供首页「最近动态」使用。"""

    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    action: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(255), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    target_type: Mapped[str] = mapped_column(String(30), default="")
    target_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class Dataset(Base):
    """数据集：素材—标签—来源三元组的集合，支持固定种子划分与版本管理。

    对应 PRD V1.1 的 Dataset 实体与 FR-03 / FR-13。
    """

    __tablename__ = "datasets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    domain: Mapped[str] = mapped_column(String(40), default="general", index=True)
    version: Mapped[str] = mapped_column(String(30), default="v1")
    split_seed: Mapped[int] = mapped_column(Integer, default=42)
    train_ratio: Mapped[float] = mapped_column(Float, default=0.8)
    export_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    samples: Mapped[list["DatasetSample"]] = relationship(
        "DatasetSample", back_populates="dataset", cascade="all, delete-orphan", lazy="selectin"
    )


class DatasetSample(Base):
    """数据集样本：一条素材 + 领域标签 + 来源血缘 + 划分结果。"""

    __tablename__ = "dataset_samples"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[int] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    material_id: Mapped[int | None] = mapped_column(
        ForeignKey("materials.id", ondelete="SET NULL"), nullable=True, index=True
    )
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(String(20), default="image")
    domain: Mapped[str] = mapped_column(String(40), default="", index=True)
    labels: Mapped[str] = mapped_column(Text, default="[]")  # JSON 数组
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    label_source: Mapped[str] = mapped_column(String(20), default="manual")  # auto / manual
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_type: Mapped[str] = mapped_column(String(30), default="local")  # 采集来源与授权类型
    split: Mapped[str] = mapped_column(String(10), default="unassigned", index=True)  # train / test / unassigned
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)

    dataset: Mapped["Dataset"] = relationship("Dataset", back_populates="samples")


class WorkflowRun(Base):
    """工作流执行实例：节点级状态、检查点、暂停恢复（FR-09）。"""

    __tablename__ = "workflow_runs"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    workflow_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending/running/paused/completed/failed
    current_step: Mapped[int] = mapped_column(Integer, default=0)
    definition: Mapped[str] = mapped_column(Text, default="[]")  # JSON：步骤序列
    checkpoint: Mapped[str] = mapped_column(Text, default="{}")  # JSON：每步结果，用于恢复
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    max_retries: Mapped[int] = mapped_column(Integer, default=2)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Approval(Base):
    """发布审批记录：以 session_id + version 为键，版本变化后原审批失效（FR-10）。"""

    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False, default="v1")
    draft: Mapped[str] = mapped_column(Text, default="{}")  # JSON：待发布草稿
    decision: Mapped[str] = mapped_column(String(20), default="pending")  # pending/approved/rejected
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)


class PublishRecord(Base):
    """发布记录：平台、适配器、状态与外部回执（FR-11）。"""

    __tablename__ = "publish_records"

    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    platform: Mapped[str] = mapped_column(String(30), default="douyin", index=True)
    adapter: Mapped[str] = mapped_column(String(30), default="mock")
    status: Mapped[str] = mapped_column(String(20), default="started", index=True)  # started/success/failed
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approval_id: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    log: Mapped[str] = mapped_column(Text, default="[]")  # JSON：逐步调用日志
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


__all__ = [
    "Base",
    "material_tags",
    "Category",
    "Tag",
    "Material",
    "DownloadRecord",
    "Task",
    "Backup",
    "Setting",
    "ActivityLog",
    "Dataset",
    "DatasetSample",
    "WorkflowRun",
    "Approval",
    "PublishRecord",
    "func",
]
