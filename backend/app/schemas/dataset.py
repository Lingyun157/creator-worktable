"""数据集请求模型：对应 FR-03 / FR-13。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = [
    "DatasetCreateIn",
    "DatasetUpdateIn",
    "SampleCreateIn",
    "SampleUpdateIn",
    "SamplesFromMaterialsIn",
]


class DatasetCreateIn(SchemaBase):
    """POST /api/v1/datasets：创建数据集。"""

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=2000)
    domain: str = Field(default="general", description="general / game / ecommerce / life / tech")
    version: str = Field(default="v1", max_length=30)
    split_seed: int = Field(default=42, ge=0)
    train_ratio: float = Field(default=0.8, ge=0.5, le=0.9)


class DatasetUpdateIn(SchemaBase):
    """PATCH /api/v1/datasets/{id}：更新数据集元信息。"""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    domain: str | None = None
    version: str | None = Field(default=None, max_length=30)
    split_seed: int | None = Field(default=None, ge=0)
    train_ratio: float | None = Field(default=None, ge=0.5, le=0.9)


class SampleCreateIn(SchemaBase):
    """POST /api/v1/datasets/{id}/samples：录入一条样本。"""

    file_path: str = Field(min_length=1)
    media_type: str = Field(default="image", description="image / video / audio")
    domain: str = Field(default="", max_length=40)
    labels: list[str] = Field(default_factory=list)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    label_source: str = Field(default="manual", description="auto / manual")
    source_url: str | None = None
    source_type: str = Field(default="local", max_length=30)
    material_id: int | None = Field(default=None, description="关联素材 ID，形成数据血缘")
    note: str = Field(default="", max_length=1000)


class SampleUpdateIn(SchemaBase):
    """PATCH /api/v1/datasets/{id}/samples/{sample_id}：人工修正标签。"""

    labels: list[str] | None = None
    domain: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=1000)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class SamplesFromMaterialsIn(SchemaBase):
    """POST /api/v1/datasets/{id}/samples/from-materials：批量从素材库导入。"""

    material_ids: list[int] = Field(default_factory=list, max_length=500)
