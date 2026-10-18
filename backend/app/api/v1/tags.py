"""标签路由（docs/API.md 第十二章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.tag import TagCreateIn, TagMergeIn, TagUpdateIn
from app.services.tag_service import TagService

router = APIRouter(tags=["标签"])


@router.get("/tags", summary="标签列表（12.1）")
def list_tags(
    request: Request,
    keyword: str | None = None,
    sort: str = Query("usage", description="usage / name / created_at"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 12.1：分页对象，items 为 Tag。"""
    return ok(TagService(db).list(keyword=keyword, sort=sort, page=page, page_size=page_size), request=request)


@router.get("/tags/hot", summary="热门标签（12.2）")
def hot_tags(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 12.2：按使用次数倒序。"""
    return ok(TagService(db).hot(limit=limit), request=request)


@router.post("/tags", status_code=201, summary="新建标签（12.3）")
def create_tag(payload: TagCreateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 12.3：名称不区分大小写唯一（40004）。"""
    return ok(TagService(db).create(payload), request=request)


@router.post("/tags/merge", summary="标签合并（12.6）")
def merge_tags(payload: TagMergeIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 12.6。"""
    return ok(TagService(db).merge(payload.source_ids, payload.target_id), request=request)


@router.put("/tags/{tag_id}", summary="更新标签（12.4）")
def update_tag(tag_id: int, payload: TagUpdateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 12.4。"""
    return ok(TagService(db).update(tag_id, payload.model_dump(exclude_unset=True)), request=request)


@router.delete("/tags/{tag_id}", summary="删除标签（12.5）")
def delete_tag(tag_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 12.5：返回 deleted / unbound_count。"""
    return ok(TagService(db).delete(tag_id), request=request)
