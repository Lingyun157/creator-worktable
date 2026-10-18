"""设置路由（docs/API.md 第十五章）。"""

from __future__ import annotations

import re
from datetime import date, datetime

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.core.utils import render_naming_template, sanitize_filename
from app.db.session import get_db
from app.schemas.setting import CleanupIn, SettingsResetIn, SettingsUpdateIn, StorageValidateIn
from app.services.settings_service import SettingsService
from app.services.storage_service import StorageService

router = APIRouter(tags=["设置"])

_PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")


@router.get("/settings", summary="读取全部设置（15.1）")
def get_settings(request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.1：返回含默认值填充的全量设置。"""
    return ok(SettingsService(db).all(), request=request)


@router.put("/settings", summary="局部更新设置（15.2）")
def update_settings(payload: SettingsUpdateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.2：值为 null 表示恢复默认；未知键 10001，路径不可写 70001。"""
    service = SettingsService(db)
    data = service.update(payload.root)
    db.commit()
    return ok(data, request=request)


@router.post("/settings/reset", summary="重置设置（15.3）")
def reset_settings(payload: SettingsResetIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.3：keys 为空表示全部重置。"""
    service = SettingsService(db)
    data = service.reset(payload.keys or None)
    db.commit()
    return ok(data, request=request)


@router.post("/settings/storage/validate", summary="校验目录可用性（15.4）")
def validate_storage_path(payload: StorageValidateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.4：校验结果放在 error 字段，不抛异常。"""
    return ok(StorageService(db).validate_path(payload), request=request)


@router.get("/settings/storage/stats", summary="存储占用统计（15.5）")
def storage_stats(request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.5。"""
    return ok(StorageService(db).storage_stats(), request=request)


@router.post("/settings/cleanup", summary="数据清理（15.6）")
def cleanup_storage(payload: CleanupIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 15.6：默认 dry_run=true，仅预演不删除。"""
    return ok(StorageService(db).cleanup(payload), request=request)


@router.get("/settings/naming-preview", summary="命名模板预览（15.7）")
def naming_preview(
    request: Request,
    template: str = Query(..., description="命名模板，如 {title}-{author}-{quality}"),
    title: str = Query("3分钟看懂量子纠缠"),
    author: str = Query("科普小王"),
    quality: str = Query("1080p"),
    platform: str = Query("bilibili"),
    date_str: str | None = Query(None, alias="date", description="预览用日期 YYYY-MM-DD"),
    index: int | None = Query(None, ge=0),
) -> dict:
    """API.md 15.7：模板实时预览，返回文件名与未知占位符。"""
    when = _parse_preview_date(date_str)
    body, unknown = render_naming_template(
        template,
        title=title,
        author=author,
        quality=quality,
        platform=platform,
        index=index,
        when=when,
    )
    # 统计非法字符：对未清洗的渲染结果做一次清洗以拿到被替换字符
    raw_rendered = _PLACEHOLDER_RE.sub(
        lambda m: {
            "title": title or "未命名",
            "author": author or "未知作者",
            "quality": quality or "",
            "platform": platform or "",
            "date": when.strftime("%Y%m%d"),
            "time": when.strftime("%H%M%S"),
            "index": f"{index:02d}" if index is not None else "",
            "id": "",
        }.get(m.group(1), ""),
        template,
    )
    _, removed = sanitize_filename(raw_rendered)

    return ok(
        {
            "template": template,
            "filename": f"{body}.mp4",
            "valid": not unknown,
            "unknown_placeholders": unknown,
            "illegal_chars_removed": removed,
        },
        request=request,
    )


def _parse_preview_date(value: str | None) -> datetime:
    """解析预览用日期，非法值回落到今天。"""
    if not value:
        return datetime.now()
    try:
        parsed = date.fromisoformat(str(value))
    except ValueError:
        return datetime.now()
    return datetime.combine(parsed, datetime.min.time())
