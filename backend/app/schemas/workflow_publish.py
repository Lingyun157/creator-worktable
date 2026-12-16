"""工作流与发布请求模型：对应 FR-09 / FR-10 / FR-11。"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .common import SchemaBase

__all__ = [
    "WorkflowCreateIn",
    "PublishPreviewIn",
    "ApprovalCreateIn",
    "ApprovalDecideIn",
    "PublishConfirmIn",
]


class WorkflowCreateIn(SchemaBase):
    """POST /api/v1/workflows：创建工作流实例。"""

    workflow_id: str = Field(min_length=1, max_length=80)
    steps: list[dict[str, Any]] = Field(default_factory=list, min_length=1)
    max_retries: int = Field(default=2, ge=0, le=5)


class PublishPreviewIn(SchemaBase):
    """POST /api/v1/publish/preview：发布预览，无副作用。"""

    platform: str = Field(default="mock", description="mock / douyin")
    draft: dict[str, Any] = Field(default_factory=dict)


class ApprovalCreateIn(SchemaBase):
    """POST /api/v1/publish/approvals：创建发布审批，工作流进入暂停。"""

    draft: dict[str, Any] = Field(default_factory=dict)
    version: str = Field(default="v1", max_length=40)


class ApprovalDecideIn(SchemaBase):
    """POST /api/v1/publish/approvals/{id}/decide：人工审批。"""

    decision: str = Field(description="approved / rejected")
    version: str | None = Field(default=None, max_length=40)


class PublishConfirmIn(SchemaBase):
    """POST /api/v1/publish/confirm：审批通过后确认发布。"""

    platform: str = Field(default="mock")
    draft: dict[str, Any] = Field(default_factory=dict)
    confirm_token: str = Field(min_length=1)
    version: str | None = Field(default=None, max_length=40)
