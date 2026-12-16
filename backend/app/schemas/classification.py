"""视频智能标注请求模型：对应 FR-02。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = ["ClassifyIn", "ClassifyFramesIn", "TrainIn"]


class ClassifyIn(SchemaBase):
    """POST /api/v1/classification/classify：标注单张图片或关键帧。"""

    file_path: str = Field(min_length=1)
    top_k: int = Field(default=3, ge=1, le=10)
    method: str = Field(default="model", description="model=分类头 / baseline=关键词规则")
    hint: str = Field(default="", description="baseline 方法用的文本线索（标题等）")


class ClassifyFramesIn(SchemaBase):
    """POST /api/v1/classification/classify-frames：多帧投票标注。"""

    frame_paths: list[str] = Field(default_factory=list, min_length=1, max_length=30)
    top_k: int = Field(default=3, ge=1, le=10)
    method: str = Field(default="model")


class TrainIn(SchemaBase):
    """POST /api/v1/classification/train：从数据集已标注样本训练分类头。"""

    dataset_id: int = Field(ge=1)
