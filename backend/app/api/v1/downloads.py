"""下载路由（docs/API.md 第七章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.core.response import build_page, ok
from app.db.session import get_db
from app.schemas.common import DeleteResultIn
from app.schemas.download import DownloadBatchIn, DownloadCreateIn
from app.services.download_service import DownloadService

router = APIRouter(tags=["下载"])


@router.post("/downloads", status_code=202, summary="创建下载任务（7.1）")
def create_download(payload: DownloadCreateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    service = DownloadService(db)
    data = service.create_downloads([payload.model_dump(exclude_none=True)])
    return ok(data, request=request)


@router.post("/downloads/batch", status_code=202, summary="批量创建下载任务（7.2）")
def create_downloads_batch(payload: DownloadBatchIn, request: Request, db: Session = Depends(get_db)) -> dict:
    service = DownloadService(db)
    defaults = payload.defaults.model_dump(exclude_none=True)
    items = []
    for item in payload.items:
        dumped = item.model_dump(exclude_none=True)
        items.append(dumped)
    data = service.create_downloads(items, defaults)
    return ok(data, request=request)


@router.get("/downloads/summary", summary="下载记录统计（7.10）")
def download_summary(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DownloadService(db).summary(), request=request)


@router.get("/downloads", summary="下载记录列表（7.3）")
def list_downloads(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    status: list[str] | None = Query(None),
    platform: str | None = None,
    media_type: str | None = None,
    keyword: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    sort_by: str = "created_at",
    order: str = "desc",
    db: Session = Depends(get_db),
) -> dict:
    service = DownloadService(db)
    rows, total = service.list_records(
        page=page,
        page_size=page_size,
        statuses=status,
        platform=platform,
        media_type=media_type,
        keyword=keyword,
        start_date=start_date,
        end_date=end_date,
        sort_by=sort_by,
        order=order,
    )
    items = [service.serialize(r) for r in rows]
    return ok(build_page(items, total, page, page_size), request=request)


@router.delete("/downloads", summary="批量删除下载记录（7.9）")
def batch_delete_downloads(payload: DeleteResultIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DownloadService(db).batch_delete(payload.ids, delete_file=payload.delete_file), request=request)


@router.get("/downloads/{record_id}", summary="下载记录详情（7.4）")
def get_download(record_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    service = DownloadService(db)
    return ok(service.serialize(service.get(record_id)), request=request)


@router.post("/downloads/{record_id}/retry", summary="重新下载（7.5）")
def retry_download(record_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DownloadService(db).retry(record_id), request=request)


@router.post("/downloads/{record_id}/open-folder", summary="打开文件位置（7.6）")
def open_download_folder(record_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DownloadService(db).open_folder(record_id), request=request)


@router.post("/downloads/{record_id}/add-to-library", summary="手动补录素材库（7.7）")
def add_download_to_library(record_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DownloadService(db).add_to_library(record_id), request=request)


@router.delete("/downloads/{record_id}", summary="删除下载记录（7.8）")
def delete_download(
    record_id: int,
    request: Request,
    delete_file: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    return ok(DownloadService(db).delete(record_id, delete_file=delete_file), request=request)
