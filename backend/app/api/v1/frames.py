"""帧工坊接口：逐帧拆解、帧序列编辑、合成导出。

长任务（拆帧 / 导出）返回 ``job_id``，前端轮询 ``GET /frames/jobs/{id}``；
编辑类操作同步返回更新后的项目。素材统一来自 ``/uploads`` 暂存区。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.constants import Platform
from app.core.errors import AppError, ErrorCode
from app.core.response import ok
from app.db.session import get_db
from app.services import frame_studio, media as media_service, upload_service
from app.services.material_service import MaterialService
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["帧工坊"])


class ExtractIn(BaseModel):
    upload_id: str = Field(min_length=1)
    name: str | None = None
    fps_mode: str = "source"           # source | custom
    fps: float | None = None
    start: float = 0.0
    end: float | None = None
    format: str = "png"                # png | jpg | webp
    scale_width: int = 0
    max_frames: int = 0


class EditIn(BaseModel):
    action: str = Field(description="replace / insert / delete / double / undo / restore")
    ids: list[str] = Field(default_factory=list)
    upload_id: str | None = None


class ExportIn(BaseModel):
    type: str = "mp4"                  # mp4 | gif | zip
    fps: float | None = None


class RegisterOutputIn(BaseModel):
    path: str = Field(min_length=1, description="导出记录里的相对路径")


def _call(fn: Callable[[], Any]) -> Any:
    """RuntimeError 统一映射为媒体处理失败，AppError 原样交给全局异常处理器。"""
    try:
        return fn()
    except AppError:
        raise
    except RuntimeError as exc:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, str(exc)) from exc


def _ffmpeg(db: Session) -> str | None:
    return SettingsService(db).ffmpeg_path()


@router.get("/frames/env", summary="帧工坊运行环境与项目列表")
def frames_env(request: Request, db: Session = Depends(get_db)) -> dict:
    ffmpeg = _ffmpeg(db)
    return ok({
        "ffmpeg": ffmpeg,
        "ffmpeg_available": media_service.ffmpeg_available(ffmpeg),
        "ffprobe": media_service.ffprobe_path(ffmpeg),
        "workspace": str(frame_studio.workspace()),
        "projects": frame_studio.list_projects(),
        "max_upload_gb": int(upload_service.MAX_UPLOAD_BYTES / 1024 ** 3),
    }, request=request)


@router.get("/frames/projects", summary="帧工坊项目列表")
def list_projects(request: Request) -> dict:
    return ok({"projects": frame_studio.list_projects()}, request=request)


@router.post("/frames/extract", summary="启动拆帧任务")
def start_extract(payload: ExtractIn, request: Request, db: Session = Depends(get_db)) -> dict:
    override = _ffmpeg(db)
    _call(lambda: frame_studio.ffmpeg_bin(override))
    data = payload.model_dump()
    jid = frame_studio.submit_job("extract", lambda j: frame_studio.do_extract(j, data, override))
    logger.info("帧工坊拆帧任务已创建：%s", jid)
    return ok({"job_id": jid}, request=request)


@router.get("/frames/jobs/{job_id}", summary="查询拆帧 / 导出任务进度")
def get_job(job_id: str, request: Request) -> dict:
    return ok(_call(lambda: frame_studio.job_view(job_id)), request=request)


@router.post("/frames/jobs/{job_id}/cancel", summary="取消拆帧 / 导出任务")
def cancel_job(job_id: str, request: Request) -> dict:
    return ok({"canceled": frame_studio.cancel_job(job_id)}, request=request)


@router.get("/frames/projects/{pid}", summary="项目与帧序列")
def get_project(pid: str, request: Request) -> dict:
    def run() -> dict:
        _, mf = frame_studio.load_manifest(pid)
        return frame_studio.project_view(mf)
    return ok({"project": _call(run)}, request=request)


@router.post("/frames/projects/{pid}/edit", summary="帧编辑（替换/插入/删除/×2/撤销/还原）")
def edit_frames(pid: str, payload: EditIn, request: Request, db: Session = Depends(get_db)) -> dict:
    override = _ffmpeg(db)
    project = _call(lambda: frame_studio.edit_frames(pid, payload.action, payload.model_dump(), override))
    return ok({"project": project}, request=request)


@router.post("/frames/projects/{pid}/purge", summary="清理未被引用的帧文件与历史快照")
def purge(pid: str, request: Request) -> dict:
    return ok(_call(lambda: frame_studio.purge_unused(pid)), request=request)


@router.post("/frames/projects/{pid}/export", summary="导出 MP4 / GIF / ZIP 帧序列")
def start_export(pid: str, payload: ExportIn, request: Request, db: Session = Depends(get_db)) -> dict:
    override = _ffmpeg(db)
    _call(lambda: frame_studio.ffmpeg_bin(override))
    _call(lambda: frame_studio.project_dir(pid))  # 提前校验 pid
    data = payload.model_dump()
    jid = frame_studio.submit_job("export", lambda j: frame_studio.do_export(j, pid, data, override))
    logger.info("帧工坊导出任务已创建：%s（项目 %s）", jid, pid)
    return ok({"job_id": jid}, request=request)


@router.delete("/frames/projects/{pid}", summary="删除项目及其帧与导出文件")
def delete_project(pid: str, request: Request) -> dict:
    return ok({"deleted": _call(lambda: frame_studio.delete_project(pid))}, request=request)


@router.get("/frames/media/{pid}/{folder}/{filename}", summary="帧原图 / 缩略图")
def frame_media(pid: str, folder: str, filename: str) -> FileResponse:
    path = _call(lambda: frame_studio.resolve_frame_file(pid, folder, filename))
    return FileResponse(path, headers={"Cache-Control": "public, max-age=3600"})


@router.get("/frames/download", summary="下载导出成品")
def download_export(request: Request, path: str = Query(...)) -> FileResponse:
    target: Path = _call(lambda: frame_studio.resolve_workspace_path(path))
    return FileResponse(target, filename=target.name, media_type="application/octet-stream")


@router.post("/frames/register-output", summary="把导出成品登记进素材库")
def register_output(
    payload: RegisterOutputIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    target = _call(lambda: frame_studio.resolve_workspace_path(payload.path))
    materials = MaterialService(db)
    target_dir = materials.resolve_target_dir(category_id=None, platform=Platform.LOCAL)
    material = materials.import_one(
        target, mode="copy", category_id=None, tags=["帧工坊"],
        skip_duplicate=False, target_dir=target_dir,
    )
    db.commit()
    return ok(
        {
            "material_id": material.id if material else None,
            "file_path": str(material.file_path) if material else None,
        },
        request=request,
    )
