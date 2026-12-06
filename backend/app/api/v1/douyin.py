"""抖音开放 CLI 路由：扫码授权、作品查询、投稿发布与评论互动。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.douyin import (
    CommentListIn,
    CommentWriteIn,
    FavoritesIn,
    VideoListIn,
    VideoPublishIn,
    VideoTextIn,
    VideoUploadIn,
)
from app.services.douyin_cli_service import DouyinCliService

router = APIRouter(tags=["抖音CLI"])


def _service(db: Session) -> DouyinCliService:
    return DouyinCliService(db)


@router.get("/douyin/capabilities", summary="抖音CLI 能力检测（是否支持投稿/评论）")
def capabilities(
    request: Request,
    refresh: bool = Query(False, description="跳过缓存重新检测本机 CLI 命令树"),
    db: Session = Depends(get_db),
) -> dict:
    return ok(_service(db).capabilities(refresh=refresh), request=request)


@router.get("/douyin/status", summary="抖音CLI 登录状态")
def status(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).status(), request=request)


@router.post("/douyin/login/begin", summary="发起扫码登录（非阻塞）")
def login_begin(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).login_begin(), request=request)


@router.post("/douyin/login/complete", summary="确认扫码登录结果")
def login_complete(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).login_complete(), request=request)


@router.post("/douyin/logout", summary="退出抖音CLI 登录")
def logout(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).logout(), request=request)


@router.get("/douyin/login/qr/{token}", summary="获取本次登录二维码 PNG")
def login_qr(token: str, db: Session = Depends(get_db)) -> FileResponse:
    path = _service(db).qr_image(token)
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.post("/douyin/videos/list", summary="查询自己的抖音作品")
def video_list(payload: VideoListIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).video_list(payload.count, payload.min_time, payload.max_time),
        request=request,
    )


@router.post("/douyin/videos/text", summary="提取抖音作品文案")
def video_text(payload: VideoTextIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).video_text(payload.video_id), request=request)


@router.post("/douyin/favorites", summary="查询抖音收藏作品")
def favorites(payload: FavoritesIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).favorites(payload.count, payload.min_time, payload.max_time),
        request=request,
    )


@router.post("/douyin/videos/upload", summary="上传本地视频，换取投稿用媒体 ID")
def video_upload(payload: VideoUploadIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).video_upload(payload.file, payload.confirm), request=request)


@router.post("/douyin/videos/publish", summary="投稿发布（confirm=false 仅预览）")
def video_publish(payload: VideoPublishIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).video_publish(
            file=payload.file,
            video_id=payload.video_id,
            title=payload.title,
            cover_image=payload.cover_image,
            cover_tsp=payload.cover_tsp,
            private_status=payload.private_status,
            download_type=payload.download_type,
            confirm=payload.confirm,
        ),
        request=request,
    )


@router.post("/douyin/comments/list", summary="查询作品评论或评论回复")
def comment_list(payload: CommentListIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).comment_list(
            payload.video_id, payload.comment_id, payload.page_size, payload.page_token,
        ),
        request=request,
    )


@router.post("/douyin/comments/write", summary="发表评论或回复（confirm=false 仅预览）")
def comment_write(payload: CommentWriteIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).comment_write(
            video_id=payload.video_id,
            text=payload.text,
            comment_id=payload.comment_id,
            confirm=payload.confirm,
        ),
        request=request,
    )
