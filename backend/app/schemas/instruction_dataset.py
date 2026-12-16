"""指令数据集请求模型：LoRA 微调数据源。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = [
    "InstructionDatasetCreateIn",
    "InstructionExamplesIn",
    "InstructionImportIn",
]


class InstructionDatasetCreateIn(SchemaBase):
    """POST /api/v1/instruction-datasets：创建指令数据集。"""

    name: str = Field(min_length=1, max_length=120)
    domain: str = Field(default="general", description="general / game / ecommerce / life / tech")
    description: str = Field(default="", max_length=2000)
    split_seed: int = Field(default=42, ge=0)
    train_ratio: float = Field(default=0.8, ge=0.5, le=0.9)


class InstructionExamplesIn(SchemaBase):
    """POST /api/v1/instruction-datasets/{name}/examples：批量录入三元组。"""

    examples: list[dict[str, str]] = Field(min_length=1, max_length=500)


class InstructionImportIn(SchemaBase):
    """POST /api/v1/instruction-datasets/{name}/import：导入 Alpaca JSONL 文本。"""

    content: str = Field(min_length=1)
