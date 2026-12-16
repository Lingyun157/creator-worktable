"""MCP 与 Skill 请求模型：对应 FR-04 / FR-05。"""

from __future__ import annotations

from typing import Any

from pydantic import Field

from .common import SchemaBase

__all__ = ["MCPCallIn", "SkillSelectIn"]


class MCPCallIn(SchemaBase):
    """POST /api/v1/mcp/call：协议级工具调用。"""

    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    allow_write: bool = Field(default=True, description="是否允许写操作工具")


class SkillSelectIn(SchemaBase):
    """POST /api/v1/skills/select：按意图自动选择 Skill。"""

    intent: str = Field(min_length=1, description="用户任务描述")
    manual_skill: str | None = Field(default=None, description="用户手动指定的 Skill 名")
