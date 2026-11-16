"""统一文件上传暂存接口（借鉴 Frame Studio 的二进制直传导入）。

前端用 XMLHttpRequest 直接 ``send(file)``，可拿到真实上传进度；服务端流式写盘，
不把整个文件读进内存，也不依赖 multipart 解析。落盘后立刻 ffprobe 返回元数据。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import AppError, ErrorCode
from app.core.response import ok
from app.db.session import get_db
from app.services import upload_service
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["文件上传"])


class CleanupIn(BaseModel):
    older_than_hours: float = Field(default=0.0, ge=0, description="仅清理早于该小时数的暂存文件，0 表示全部")


@router.post("/uploads", summary="流式上传文件到暂存区（返回探测元数据）")
async def create_upload(
    request: Request,
    name: str = Query(default="source", description="原始文件名，仅用于暂存命名"),
    db: Session = Depends(get_db),
) -> dict:
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > upload_service.MAX_UPLOAD_BYTES:
        raise AppError(ErrorCode.VALIDATION_ERROR, "单个文件超过 4GB 上限")

    upload_id, target = upload_service.new_target(name)
    written = 0
    try:
        with target.open("wb") as fh:
            async for chunk in request.stream():
                if not chunk:
                    continue
                written += len(chunk)
                if written > upload_service.MAX_UPLOAD_BYTES:
                    raise AppError(ErrorCode.VALIDATION_ERROR, "单个文件超过 4GB 上限")
                fh.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise

    if written == 0:
        target.unlink(missing_ok=True)
        raise AppError(ErrorCode.VALIDATION_ERROR, "上传内容为空")

    ffmpeg = SettingsService(db).ffmpeg_path()
    info = upload_service.inspect(target, upload_id, ffmpeg)
    logger.info("上传暂存完成：%s（%d 字节，类型 %s）", upload_id, written, info["media_type"])
    return ok(info, request=request)


@router.get("/uploads", summary="列出暂存区文件")
def list_uploads(request: Request) -> dict:
    return ok({"items": upload_service.list_uploads()}, request=request)


@router.post("/uploads/cleanup", summary="清理未被帧工坊项目引用的暂存文件")
def cleanup_uploads(payload: CleanupIn, request: Request) -> dict:
    result = upload_service.cleanup(
        keep=upload_service.referenced_upload_ids(),
        older_than_hours=payload.older_than_hours,
    )
    return ok(result, request=request)


@router.delete("/uploads/{upload_id}", summary="删除单个暂存文件")
def delete_upload(upload_id: str, request: Request) -> dict:
    removed = upload_service.delete(upload_id)
    return ok({"removed": removed}, request=request)
