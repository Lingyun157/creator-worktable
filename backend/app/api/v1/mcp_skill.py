"""MCP Server 与 Skill 路由：FR-04 / FR-05。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.mcp_skill import MCPCallIn, SkillSelectIn
from app.services.mcp_service import MCPService
from app.services.skill_service import SkillService

router = APIRouter()


# ----------------------------------------------------------------------
# MCP Server
# ----------------------------------------------------------------------

@router.get("/mcp", summary="MCP Server 元信息")
def mcp_info(request: Request = None) -> dict:
    return ok(MCPService().info(), request=request)


@router.get("/mcp/tools", summary="MCP tools/list：工具清单与 Schema")
def mcp_tools(
    allow_write: bool = Query(default=True),
    request: Request = None,
) -> dict:
    return ok(MCPService().tools_list(allow_write=allow_write), request=request)


@router.post("/mcp/call", summary="MCP tools/call：真实执行工具")
def mcp_call(
    payload: MCPCallIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    result = MCPService(db).call(payload.name, payload.arguments, allow_write=payload.allow_write)
    # MCP 协议层的错误不抛 HTTP 异常，而是以 isError 结构返回；
    # 这里用 ok 包装，data 内保留 isError 字段供客户端判断。
    return ok(result, request=request)


# ----------------------------------------------------------------------
# Skill 注册表
# ----------------------------------------------------------------------

@router.get("/skills", summary="Skill 元数据清单（渐进式披露第一层）")
def list_skills(request: Request = None) -> dict:
    items = SkillService().list_metadata()
    return ok({"skills": items, "count": len(items)}, request=request)


@router.get("/skills/{name}", summary="加载 Skill 完整正文（命中后）")
def get_skill(name: str, request: Request = None) -> dict:
    return ok(SkillService().get_full(name), request=request)


@router.post("/skills/select", summary="按意图自动选择 Skill（可手动覆盖）")
def select_skill(payload: SkillSelectIn, request: Request = None) -> dict:
    return ok(
        SkillService().select(payload.intent, manual_skill=payload.manual_skill),
        request=request,
    )
