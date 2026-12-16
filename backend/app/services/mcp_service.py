"""MCP Server 服务化（FR-04）。

把工作台已有的 Function Calling 工具按 Model Context Protocol 的
tools/list / tools/call 形态暴露。复用 agent.tools 的 ToolSpec 与真实 handler，
不重复定义工具 schema，保证 Agent 对话入口与 MCP 入口工具一致。

结构化错误：调用失败返回 {"isError": true, "content": [...]}，
而不是静默失败或抛裸异常，满足 PRD 5.1 的验收标准。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.services.agent import tools as agent_tools
from app.services.agent.tools import ToolContext
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

SERVER_INFO = {
    "name": "creator-workbench",
    "version": "1.1.0",
    "description": "创作者多功能工作台 MCP Server：素材、工具、任务与创作能力标准化暴露",
}


class MCPService:
    def __init__(self, db: Session | None = None) -> None:
        self.db = db

    def info(self) -> dict[str, Any]:
        return {**SERVER_INFO, "transport": "http", "endpoint": "/api/v1/mcp"}

    def tools_list(self, *, allow_write: bool = True) -> dict[str, Any]:
        items = [t.to_mcp() for t in agent_tools.specs(allow_write=allow_write)]
        return {"tools": items, "count": len(items)}

    def call(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        *,
        allow_write: bool = True,
    ) -> dict[str, Any]:
        """协议级 tools/call：与 Agent 对话入口同源，真实执行工具 handler。"""
        args = arguments or {}
        if not isinstance(args, dict):
            return self._error("INVALID_ARGUMENTS", "参数必须是对象", name)
        spec = agent_tools.TOOLS.get(name)
        if spec is None:
            return self._error("TOOL_NOT_FOUND", f"未知工具：{name}", name)

        required = set(spec.parameters.get("required", []))
        missing = sorted(required - set(args.keys()))
        if missing:
            return self._error(
                "INVALID_ARGUMENTS", f"缺少必填参数：{', '.join(missing)}", name, missing=missing
            )
        if self.db is None:
            return self._error("NO_CONTEXT", "MCP 工具执行需要数据库会话", name)

        ctx = ToolContext(db=self.db, settings=SettingsService(self.db), allow_write=allow_write)
        try:
            result = agent_tools.invoke(ctx, name, args)
        except AppError as e:
            logger.warning("MCP 工具 %s 业务失败：%s", name, e.message)
            return self._error("TOOL_ERROR", e.message, name, code=e.code)
        except Exception as e:  # noqa: BLE001 - 协议层必须结构化所有异常
            logger.exception("MCP 工具 %s 执行异常", name)
            return self._error("INTERNAL_ERROR", str(e)[:300], name)

        return {
            "isError": False,
            "content": [{"type": "text", "text": self._stringify(result)}],
            "tool": name,
            "structuredContent": result if isinstance(result, (dict, list)) else {"result": result},
        }

    @staticmethod
    def _stringify(value: Any) -> str:
        import json

        try:
            return json.dumps(value, ensure_ascii=False, default=str)[:8000]
        except (TypeError, ValueError):
            return str(value)[:8000]

    @staticmethod
    def _error(code: str, message: str, tool: str, **extra: Any) -> dict[str, Any]:
        return {
            "isError": True,
            "content": [{"type": "text", "text": message}],
            "error": {"code": code, "tool": tool, **extra},
        }
