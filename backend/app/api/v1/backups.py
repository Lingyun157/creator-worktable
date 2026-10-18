"""备份路由（docs/API.md 第十四章）。

`POST /backups` 为异步任务：先落 backups 记录，再创建并投递 backup 类型任务，
真正的打包由任务执行器读取 `task.params` 完成。
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import build_page, ok
from app.core.utils import open_in_explorer
from app.db.session import get_db
from app.schemas.backup import BackupCreateIn
from app.services.backup_service import BackupService
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

router = APIRouter(tags=["备份"])


@router.post("/backups", status_code=202, summary="创建备份任务（14.1）")
def create_backup(payload: BackupCreateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 14.1：返回 task_id / backup_id / status / 预估文件数与体积。"""
    service = BackupService(db)
    created = service.create_task_payload(payload, db)

    backup = created["backup"]
    task_service = TaskService(db)
    task = task_service.create_task(
        type_="backup",
        title=created["title"],
        params=created["params"],
        ref_id=backup.id,
        max_retries=1,
    )
    backup.task_id = task.id
    db.commit()
    task_service.enqueue(task)

    return ok(
        {
            "task_id": task.id,
            "backup_id": backup.id,
            "status": "queued",
            "estimated_files": created["estimated_files"],
            "estimated_size": created["estimated_size"],
        },
        request=request,
    )


@router.get("/backups", summary="备份记录列表（14.2）")
def list_backups(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    status: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """API.md 14.2：分页对象。"""
    data = BackupService(db).list_backups(page=page, page_size=page_size, status=status)
    return ok(build_page(data["items"], data["total"], page, page_size), request=request)


@router.get("/backups/{backup_id}", summary="备份记录详情（14.3）")
def get_backup(backup_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 14.3：不存在返回 10002。"""
    service = BackupService(db)
    return ok(service.to_dict(service.get(backup_id)), request=request)


@router.post("/backups/{backup_id}/open-folder", summary="打开备份所在目录（14.4）")
def open_backup_folder(backup_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 14.4：返回 opened / path（zip 取所在目录，copy 取目录本体）。"""
    backup = BackupService(db).get(backup_id)
    raw = backup.target_path
    if raw:
        path = Path(raw)
        directory = path.parent if path.is_file() else path
    else:
        directory = Path(str(SettingsService(db).backup_dir()))
    opened = open_in_explorer(directory, select=False)
    return ok({"opened": bool(opened), "path": str(directory)}, request=request)


@router.delete("/backups/{backup_id}", summary="删除备份记录（14.5）")
def delete_backup(
    backup_id: int,
    request: Request,
    delete_file: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 14.5：可选同时删除产出文件/目录。"""
    return ok(BackupService(db).delete(backup_id, delete_file=delete_file), request=request)
