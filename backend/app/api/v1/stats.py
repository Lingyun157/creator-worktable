"""首页统计路由（docs/API.md 第十六章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.services.stats_service import activity, dashboard, trend

router = APIRouter(tags=["统计"])


@router.get("/stats/dashboard", summary="首页总览（16.1）")
def stats_dashboard(request: Request, db: Session = Depends(get_db)) -> dict:
    """API.md 16.1：一次请求聚合全部卡片数据。"""
    return ok(dashboard(db), request=request)


@router.get("/stats/trend", summary="近 N 天趋势（16.2）")
def stats_trend(
    request: Request,
    days: int = Query(7, ge=1, le=90),
    metric: str = Query("download", description="download / material / size"),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 16.2。"""
    return ok(trend(db, days=days, metric=metric), request=request)


@router.get("/stats/activity", summary="最近操作动态（16.3）")
def stats_activity(
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> dict:
    """API.md 16.3。"""
    return ok(activity(db, limit=limit), request=request)
