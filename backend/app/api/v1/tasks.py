"""任务中心路由（docs/API.md 第八章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import build_page, ok
from app.db.session import get_db
from app.schemas.task import ClearFinishedIn
from app.services.task_service import TaskService

router = APIRouter(tags=["任务"])


@router.get("/tasks/summary", summary="各状态任务计数（8.6）")
def task_summary(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(TaskService(db).summary(), request=request)


@router.post("/tasks/clear-finished", summary="清理终态任务记录（8.5）")
def clear_finished(payload: ClearFinishedIn, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    count = service.clear_finished(payload.statuses, payload.older_than_days)
    db.commit()
    return ok({"deleted_count": count}, request=request)


@router.get("/tasks", summary="任务列表（8.1）")
def list_tasks(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    type: list[str] | None = Query(None),
    status: list[str] | None = Query(None),
    ref_id: int | None = None,
    keyword: str | None = None,
    active_only: bool = False,
    db: Session = Depends(get_db),
) -> dict:
    service = TaskService(db)
    rows, total = service.list(
        page=page,
        page_size=page_size,
        types=type,
        statuses=status,
        ref_id=ref_id,
        keyword=keyword,
        active_only=active_only,
    )
    return ok(build_page([service.serialize(t) for t in rows], total, page, page_size), request=request)


@router.get("/tasks/{task_id}", summary="任务详情（8.2）")
def get_task(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    return ok(service.serialize(service.get(task_id)), request=request)


@router.post("/tasks/{task_id}/pause", summary="暂停任务（8.3）")
def pause_task(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    task = service.get(task_id)
    service.pause(task)
    return ok({"id": task.id, "status": task.status}, request=request)


@router.post("/tasks/{task_id}/resume", summary="继续任务（8.3）")
def resume_task(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    task = service.get(task_id)
    service.resume(task)
    return ok({"id": task.id, "status": task.status}, request=request)


@router.post("/tasks/{task_id}/cancel", summary="取消任务（8.3）")
def cancel_task(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    task = service.get(task_id)
    service.cancel(task)
    db.refresh(task)
    return ok({"id": task.id, "status": task.status}, request=request)


@router.post("/tasks/{task_id}/retry", summary="重试任务（8.3）")
def retry_task(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = TaskService(db)
    task = service.get(task_id)
    service.retry(task)
    return ok({"id": task.id, "status": task.status}, request=request)


@router.delete("/tasks/{task_id}", summary="删除任务记录（8.4）")
def delete_task(
    task_id: str,
    request: Request,
    delete_file: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    service = TaskService(db)
    deleted = service.delete(task_id)
    db.commit()
    return ok({"deleted": deleted, "file_deleted": False}, request=request)
