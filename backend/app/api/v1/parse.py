"""链接解析路由（docs/API.md 第六章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.parse import BatchParseIn, ParseIn
from app.services.parse_service import ParseService

router = APIRouter(tags=["解析"])


@router.get("/parse/platforms", summary="支持的平台与素材类型（6.1）")
def list_platforms(request: Request) -> dict:
    return ok(ParseService.platforms(), request=request)


@router.post("/parse", summary="解析单条链接（6.2）")
def parse_url(payload: ParseIn, request: Request, db: Session = Depends(get_db)) -> dict:
    service = ParseService(db)
    result, reason = service.parse(
        payload.url,
        expand_collection=payload.expand_collection,
        force_refresh=payload.force_refresh,
    )
    data = result.to_dict()
    data["parse_token"] = service.issue_token(result)
    if reason:
        data["mock_reason"] = reason
    return ok(data, request=request)


@router.post("/parse/batch", summary="批量解析（6.3）")
def parse_batch(payload: BatchParseIn, request: Request, db: Session = Depends(get_db)) -> dict:
    service = ParseService(db)
    data = service.parse_batch(payload.urls, expand_collection=payload.expand_collection)
    # 为每条成功的结果签发解析凭证，便于直接下载
    for item in data["items"]:
        if item["success"] and item.get("result"):
            item["result"] = {**item["result"]}
    return ok(data, request=request)
