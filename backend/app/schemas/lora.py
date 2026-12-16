"""QLoRA 训练请求模型。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = ["LoraConfigIn", "LoraEvalIn", "LoraStartIn"]


class LoraConfigIn(SchemaBase):
    """训练超参（默认适配 RTX 4050 Laptop 6GB）。"""

    base_model: str = Field(default="Qwen/Qwen2.5-1.5B-Instruct", max_length=120)
    epochs: int = Field(default=3, ge=1, le=20)
    batch_size: int = Field(default=1, ge=1, le=8)
    grad_accum: int = Field(default=8, ge=1, le=64)
    lr: float = Field(default=2e-4, gt=0, le=1e-2)
    lora_r: int = Field(default=16, ge=1, le=64)
    max_seq_len: int = Field(default=512, ge=128, le=1024)
    seed: int = Field(default=42, ge=0)


class LoraStartIn(LoraConfigIn):
    """POST /api/v1/lora/{name}/start。"""

    wait: bool = Field(default=False, description="true=同步等待完成；false=后台启动")
    timeout: int = Field(default=3600, ge=60, le=86400)


class LoraEvalIn(SchemaBase):
    """POST /api/v1/lora/{name}/evaluations：记录基座 vs 微调对照。"""

    baseline_model: str = Field(min_length=1, max_length=120)
    tuned_model: str = Field(min_length=1, max_length=120)
    task: str = Field(min_length=1, max_length=200)
    baseline_score: float
    tuned_score: float
    note: str = Field(default="", max_length=2000)
