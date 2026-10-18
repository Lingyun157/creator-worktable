"""分类路由（docs/API.md 第十一章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.category import CategoryCreateIn, CategoryReorderIn, CategoryUpdateIn
from app.services.category_service import CategoryService

router = APIRouter(tags=["分类"])


@router.get("/categories", summary="分类树 / 扁平列表（11.1）")
def list_categories(
    request: Request,
    tree: bool = True,
    with_count: bool = True,
    db: Session = Depends(get_db),
) -> dict:
    """API.md 11.1：tree=false 时返回扁平列表。"""
    service = CategoryService(db)
    if tree:
        return ok(service.tree(with_count=with_count), request=request)
    items = service.flat(with_count=with_count)
    return ok({"items": items, "total": len(items)}, request=request)


@router.post("/categories", status_code=201, summary="新建分类（11.2）")
def create_category(payload: CategoryCreateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 11.2：同名同父冲突 10003，层级最深 3 级。"""
    return ok(CategoryService(db).create(payload), request=request)


@router.post("/categories/reorder", summary="分类拖拽排序（11.6）")
def reorder_categories(payload: CategoryReorderIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 11.6。"""
    return ok(CategoryService(db).reorder(payload), request=request)


@router.get("/categories/{category_id}", summary="分类详情（11.3）")
def get_category(category_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 11.3：不存在返回 40003。"""
    return ok(CategoryService(db).get_detail(category_id), request=request)


@router.put("/categories/{category_id}", summary="更新分类（11.4）")
def update_category(
    category_id: int,
    payload: CategoryUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """API.md 11.4：仅更新请求体中出现过的字段。"""
    return ok(CategoryService(db).update(category_id, payload.model_dump(exclude_unset=True)), request=request)


@router.delete("/categories/{category_id}", summary="删除分类（11.5）")
def delete_category(
    category_id: int,
    request: Request,
    move_to: int | None = Query(None, description="素材迁移目标分类 id，缺省时移到「自用素材」"),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 11.5：返回 deleted / moved_count / deleted_children。"""
    return ok(CategoryService(db).delete(category_id, move_to=move_to), request=request)
