"""首页统计服务：总览看板、趋势、操作动态。

对应 docs/API.md 第十六章「首页统计 Stats」。
所有统计均使用 SQL ``func.count`` / ``func.sum`` 聚合，不在内存中遍历全表。
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.constants import ACTIVE_STATUSES, TaskStatus
from app.core.utils import dir_total_size, disk_usage_info, fmt_dt, human_size
from app.db.models import ActivityLog, DownloadRecord, Material, Task
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

# 重复检测阈值：使用率超过该百分比时给出磁盘告警
DISK_WARN_PERCENT = 90.0
DASHBOARD_TASK_LIMIT = 5
DASHBOARD_MATERIAL_LIMIT = 8


# --------------------------------------------------------------------------
# 序列化
# --------------------------------------------------------------------------


def task_to_dict(task: Task) -> dict[str, Any]:
    """任务出参（API.md 4.3），时间统一 fmt_dt。"""
    return {
        "id": task.id,
        "type": task.type,
        "status": task.status,
        "progress": round(float(task.progress or 0.0), 1),
        "title": task.title,
        "result": _loads(task.result),
        "error_code": task.error_code,
        "error_message": task.error_message,
        "retry_count": int(task.retry_count or 0),
        "max_retries": int(task.max_retries or 0),
        "speed": task.speed,
        "downloaded_bytes": int(task.downloaded_bytes or 0),
        "total_bytes": int(task.total_bytes or 0),
        "eta": task.eta,
        "material_id": task.material_id,
        "ref_id": task.ref_id,
        "parent_task_id": task.parent_task_id,
        "celery_id": task.celery_id,
        "created_at": fmt_dt(task.created_at),
        "started_at": fmt_dt(task.started_at),
        "finished_at": fmt_dt(task.finished_at),
    }


def _loads(raw: str | None) -> Any:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def material_to_dict(material: Material, tags: list[dict] | None = None) -> dict[str, Any]:
    """素材出参（API.md 4.2）。"""
    return {
        "id": material.id,
        "title": material.title,
        "author": material.author,
        "platform": material.platform,
        "media_type": material.media_type,
        "file_path": str(material.file_path),
        "file_name": material.file_name,
        "file_size": int(material.file_size or 0),
        "ext": material.ext,
        "duration": material.duration,
        "width": material.width,
        "height": material.height,
        "quality": material.quality,
        "cover_path": str(material.cover_path) if material.cover_path else None,
        "cover_url": material.cover_url,
        "category_id": material.category_id,
        "category_name": material.category.name if material.category else None,
        "tags": tags if tags is not None else [
            {"id": t.id, "name": t.name, "color": t.color} for t in material.tags
        ],
        "notes": material.notes,
        "source_url": material.source_url,
        "source_id": material.source_id,
        "fingerprint": material.fingerprint,
        "status": material.status,
        "is_duplicate": False,  # 由调用方按指纹补齐
        "duplicate_group_id": None,
        "created_at": fmt_dt(material.created_at),
        "updated_at": fmt_dt(material.updated_at),
        "downloaded_at": fmt_dt(material.downloaded_at),
    }


# --------------------------------------------------------------------------
# 内部聚合
# --------------------------------------------------------------------------


def _today_start() -> datetime:
    return datetime.combine(date.today(), time.min)


def _material_totals(db: Session) -> tuple[int, int, float]:
    row = db.execute(
        select(
            func.count(Material.id),
            func.coalesce(func.sum(Material.file_size), 0),
            func.coalesce(func.sum(Material.duration), 0),
        )
    ).one()
    return int(row[0] or 0), int(row[1] or 0), float(row[2] or 0.0)


def _download_stats(db: Session) -> dict[str, Any]:
    total = int(db.scalar(select(func.count(DownloadRecord.id))) or 0)
    today = int(
        db.scalar(
            select(func.count(DownloadRecord.id)).where(DownloadRecord.created_at >= _today_start())
        )
        or 0
    )
    failed = int(
        db.scalar(
            select(func.count(DownloadRecord.id)).where(DownloadRecord.status == "failed")
        )
        or 0
    )
    success = int(
        db.scalar(
            select(func.count(DownloadRecord.id)).where(DownloadRecord.status == "success")
        )
        or 0
    )
    return {
        "total": total,
        "today": today,
        "success_rate": round(success / total * 100, 1) if total else 0.0,
        "failed": failed,
    }


def _task_stats(db: Session) -> dict[str, Any]:
    rows = db.execute(select(Task.status, func.count(Task.id)).group_by(Task.status)).all()
    by_status = {str(s): int(n) for s, n in rows}
    active = sum(by_status.get(str(s), 0) for s in ACTIVE_STATUSES)
    return {
        "active": active,
        "queued": by_status.get(str(TaskStatus.QUEUED), 0),
        "running": by_status.get(str(TaskStatus.RUNNING), 0),
        "paused": by_status.get(str(TaskStatus.PAUSED), 0),
        "failed": by_status.get(str(TaskStatus.FAILED), 0),
    }


def _duplicate_stats(db: Session) -> dict[str, Any]:
    rows = db.execute(
        select(
            Material.fingerprint,
            func.count(Material.id),
            func.coalesce(func.sum(Material.file_size), 0),
            func.coalesce(func.max(Material.file_size), 0),
        )
        .where(Material.fingerprint.is_not(None), Material.fingerprint != "", Material.status == "ready")
        .group_by(Material.fingerprint)
        .having(func.count(Material.id) > 1)
    ).all()
    group_count = len(rows)
    duplicate_count = sum(int(n) - 1 for _, n, _, _ in rows)
    wasted = sum(int(total) - int(biggest) for _, _, total, biggest in rows)
    return {"group_count": group_count, "duplicate_count": duplicate_count, "wasted_bytes": int(wasted)}


def _fingerprint_flags(db: Session, fingerprints: list[str]) -> set[str]:
    """返回存在重复（同指纹 >1 条）的指纹集合。"""
    fps = [f for f in fingerprints if f]
    if not fps:
        return set()
    rows = db.execute(
        select(Material.fingerprint)
        .where(Material.fingerprint.in_(fps))
        .group_by(Material.fingerprint)
        .having(func.count(Material.id) > 1)
    ).all()
    return {str(r[0]) for r in rows}


# --------------------------------------------------------------------------
# 对外接口
# --------------------------------------------------------------------------


def dashboard(db: Session) -> dict[str, Any]:
    """首页总览（API.md 16.1）。"""
    settings = SettingsService(db)
    total, size, duration = _material_totals(db)
    today_added = int(
        db.scalar(select(func.count(Material.id)).where(Material.created_at >= _today_start())) or 0
    )

    downloads = _download_stats(db)
    tasks = _task_stats(db)

    download_dir = settings.download_dir()
    disk = disk_usage_info(download_dir)
    temp_size = dir_total_size(config.temp_path)[0]

    platform_rows = db.execute(
        select(
            Material.platform,
            func.count(Material.id),
            func.coalesce(func.sum(Material.file_size), 0),
        )
        .group_by(Material.platform)
        .order_by(func.count(Material.id).desc())
    ).all()
    by_platform = [
        {"platform": str(p), "count": int(n), "size": int(s or 0)} for p, n, s in platform_rows
    ]

    media_rows = db.execute(
        select(Material.media_type, func.count(Material.id))
        .group_by(Material.media_type)
        .order_by(func.count(Material.id).desc())
    ).all()
    by_media_type = [{"media_type": str(m), "count": int(n)} for m, n in media_rows]

    recent_tasks = [
        task_to_dict(t)
        for t in db.scalars(
            select(Task).order_by(Task.created_at.desc(), Task.id.desc()).limit(DASHBOARD_TASK_LIMIT)
        ).all()
    ]

    recent_rows = list(
        db.scalars(
            select(Material)
            .order_by(Material.created_at.desc(), Material.id.desc())
            .limit(DASHBOARD_MATERIAL_LIMIT)
        ).all()
    )
    dup_fps = _fingerprint_flags(db, [m.fingerprint for m in recent_rows])
    recent_materials = []
    for m in recent_rows:
        item = material_to_dict(m)
        item["is_duplicate"] = bool(m.fingerprint and m.fingerprint in dup_fps)
        recent_materials.append(item)

    duplicates = _duplicate_stats(db)
    missing_count = int(
        db.scalar(select(func.count(Material.id)).where(Material.status == "missing")) or 0
    )

    notices: list[dict[str, Any]] = []
    if duplicates["group_count"]:
        notices.append(
            {
                "level": "warning",
                "code": "DEDUP",
                "message": (
                    f"检测到 {duplicates['group_count']} 组重复素材，"
                    f"可释放 {human_size(duplicates['wasted_bytes'])} 空间"
                ),
                "action": "/materials?only_duplicate=true",
            }
        )
    if missing_count:
        notices.append(
            {
                "level": "warning",
                "code": "MISSING",
                "message": f"有 {missing_count} 个素材文件已丢失，建议重新定位或清理记录",
                "action": "/settings?tab=storage",
            }
        )
    if float(disk.get("usage_percent") or 0.0) >= DISK_WARN_PERCENT:
        notices.append(
            {
                "level": "danger",
                "code": "DISK",
                "message": (
                    f"磁盘使用率已达 {disk['usage_percent']}%，"
                    f"剩余 {human_size(disk.get('free', 0))}，建议清理空间"
                ),
                "action": "/settings?tab=storage",
            }
        )

    return {
        "materials": {
            "total": total,
            "size": size,
            "duration": round(duration, 3),
            "today_added": today_added,
        },
        "downloads": downloads,
        "tasks": tasks,
        "storage": {
            "library_size": size,
            "temp_size": int(temp_size),
            "disk_free": int(disk.get("free", 0)),
            "usage_percent": float(disk.get("usage_percent", 0.0)),
        },
        "by_platform": by_platform,
        "by_media_type": by_media_type,
        "recent_tasks": recent_tasks,
        "recent_materials": recent_materials,
        "duplicates": duplicates,
        "missing_count": missing_count,
        "notices": notices,
    }


def trend(db: Session, days: int = 7, metric: str = "download") -> dict[str, Any]:
    """近 N 天趋势（API.md 16.2）。metric: download / material / size。"""
    days = max(1, min(90, int(days or 7)))
    metric = metric if metric in {"download", "material", "size"} else "download"
    start_day = date.today() - timedelta(days=days - 1)
    start_dt = datetime.combine(start_day, time.min)

    download_rows = db.execute(
        select(func.date(DownloadRecord.created_at), func.count(DownloadRecord.id))
        .where(DownloadRecord.created_at >= start_dt)
        .group_by(func.date(DownloadRecord.created_at))
    ).all()
    downloads = {str(d): int(n) for d, n in download_rows}

    material_rows = db.execute(
        select(
            func.date(Material.created_at),
            func.count(Material.id),
            func.coalesce(func.sum(Material.file_size), 0),
        )
        .where(Material.created_at >= start_dt)
        .group_by(func.date(Material.created_at))
    ).all()
    materials = {str(d): (int(n), int(s or 0)) for d, n, s in material_rows}

    items: list[dict[str, Any]] = []
    total = 0
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        key = day.isoformat()
        dl = downloads.get(key, 0)
        mt_count, mt_size = materials.get(key, (0, 0))
        items.append({"date": key, "download_count": dl, "material_count": mt_count, "size": mt_size})
        total += {"download": dl, "material": mt_count, "size": mt_size}[metric]

    return {"metric": metric, "days": days, "items": items, "total": int(total)}


def activity(db: Session, limit: int = 10) -> dict[str, Any]:
    """最近操作动态（API.md 16.3）。"""
    limit = min(50, max(1, int(limit or 10)))
    rows = db.scalars(
        select(ActivityLog).order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc()).limit(limit)
    ).all()
    return {
        "items": [
            {
                "id": log.id,
                "action": log.action,
                "title": log.title,
                "detail": log.detail,
                "target_type": log.target_type,
                "target_id": log.target_id,
                "created_at": fmt_dt(log.created_at),
            }
            for log in rows
        ]
    }


def record_activity(
    db: Session,
    action: str,
    title: str,
    detail: str = "",
    target_type: str = "",
    target_id: int | None = None,
) -> ActivityLog | None:
    """写入一条操作动态（供下载/素材/工具/备份等模块调用）。"""
    try:
        log = ActivityLog(
            action=str(action)[:30],
            title=str(title)[:255],
            detail=str(detail or ""),
            target_type=str(target_type or "")[:30],
            target_id=target_id,
        )
        db.add(log)
        db.flush()
        return log
    except Exception:  # noqa: BLE001 - 动态记录失败不应影响主流程
        logger.warning("写入操作动态失败：action=%s title=%s", action, title, exc_info=True)
        return None


class StatsService:
    """薄封装，便于依赖注入风格的调用。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    def dashboard(self) -> dict[str, Any]:
        """API.md 16.1。"""
        return dashboard(self.db)

    def trend(self, days: int = 7, metric: str = "download") -> dict[str, Any]:
        """API.md 16.2。"""
        return trend(self.db, days, metric)

    def activity(self, limit: int = 10) -> dict[str, Any]:
        """API.md 16.3。"""
        return activity(self.db, limit)

    def record_activity(
        self,
        action: str,
        title: str,
        detail: str = "",
        target_type: str = "",
        target_id: int | None = None,
    ) -> ActivityLog | None:
        """写入操作动态。"""
        return record_activity(self.db, action, title, detail, target_type, target_id)


def get_stats_service(db: Session) -> StatsService:
    return StatsService(db)
