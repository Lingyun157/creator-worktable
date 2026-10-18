"""系统与合规路由（docs/API.md 第五章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.system import DisclaimerAcceptIn, PickPathIn
from app.services import system_service

router = APIRouter(tags=["系统"])


@router.get("/system/health", summary="服务健康与依赖探测（5.1）")
def system_health(request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 5.1：前端启动时调用，用于提示模拟模式与 ffmpeg 缺失。"""
    return ok(system_service.health(db), request=request)


@router.get("/system/version", summary="版本信息（5.2）")
def system_version(request: Request) -> dict:
    """API.md 5.2。"""
    return ok(system_service.version_info(), request=request)


@router.get("/system/check-update", summary="检查更新（5.3）")
def system_check_update(
    request: Request,
    force: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 5.3：结果缓存 6 小时，失败返回 70002。"""
    return ok(system_service.check_update(force=force, db=db), request=request)


@router.get("/system/disclaimer", summary="免责声明正文（5.4）")
def system_disclaimer(request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 5.4：首次启动必须展示。"""
    return ok(system_service.disclaimer(db), request=request)


@router.post("/system/disclaimer/accept", summary="确认免责声明（5.5）")
def system_accept_disclaimer(
    payload: DisclaimerAcceptIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """API.md 5.5：写入 compliance.disclaimer_accepted / version。"""
    return ok(
        system_service.accept_disclaimer(db, version=payload.version, accepted=payload.accepted),
        request=request,
    )


@router.post("/system/pick-path", summary="弹出系统目录/文件选择对话框")
def system_pick_path(payload: PickPathIn, request: Request) -> dict:
    """调用系统原生文件选择对话框，返回选中的绝对路径。

    mode: directory / file / files
    """
    return ok(
        system_service.pick_path(initial_dir=payload.initial_dir, mode=payload.mode),
        request=request,
    )
