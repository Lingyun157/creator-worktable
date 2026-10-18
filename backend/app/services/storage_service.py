"""存储服务：路径校验、占用统计、数据清理。

对应 docs/API.md 第十五章的 15.4 / 15.5 / 15.6。
清理接口默认 dry_run=True，只有显式传 False 才真正执行删除。
"""

from __future__ import annotations

import logging
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.constants import TERMINAL_STATUSES, CleanupTarget, DupStrategy, QUALITY_RANK
from app.core.errors import invalid_path, validation_error
from app.core.utils import dir_total_size, disk_usage_info
from app.db.models import Category, Material, Task
from app.services.category_service import payload_dict
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

DEFAULT_TARGETS = [CleanupTarget.TEMP, CleanupTarget.CACHE]

DESCRIPTIONS: dict[str, str] = {
    CleanupTarget.TEMP: "下载临时分片文件",
    CleanupTarget.CACHE: "缩略图与解析缓存",
    CleanupTarget.ORPHAN_DB: "记录存在但文件已删除",
    CleanupTarget.MISSING_FILES: "标记为文件丢失的素材记录",
    CleanupTarget.DUPLICATES: "重复素材记录（仅删除数据库记录，不删除物理文件）",
    CleanupTarget.OLD_TASKS: "超过保留期的历史任务记录",
}


class StorageService:
    """存储相关操作。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 15.4 路径校验
    # ------------------------------------------------------------------

    def validate_path(self, payload: Any) -> dict[str, Any]:
        """校验目录可用性（API.md 15.4）。失败信息放在 error 字段而不抛异常。"""
        data = payload_dict(payload)
        raw = str(data.get("path") or "").strip()
        if not raw:
            raise validation_error("路径不能为空")
        create = bool(data.get("create", False))

        path = Path(raw).expanduser()
        try:
            path = path.resolve()
        except OSError as exc:
            raise invalid_path(f"路径无法解析：{raw}") from exc

        info: dict[str, Any] = {
            "path": str(path),
            "exists": path.exists(),
            "created": False,
            "writable": False,
            "is_dir": path.is_dir() if path.exists() else True,
            "free_space": None,
            "error": None,
        }
        try:
            if not path.exists():
                if create:
                    path.mkdir(parents=True, exist_ok=True)
                    info["created"] = True
                    info["exists"] = True
                else:
                    info["error"] = f"路径不存在：{path}"
                    return info
            if not path.is_dir():
                info["is_dir"] = False
                info["error"] = f"路径不是目录：{path}"
                return info
            info["writable"] = os.access(path, os.W_OK)
            if not info["writable"]:
                info["error"] = f"路径不可写：{path}"
            info["free_space"] = shutil.disk_usage(str(path)).free
        except OSError as exc:
            info["error"] = str(exc)
        return info

    # ------------------------------------------------------------------
    # 15.5 存储统计
    # ------------------------------------------------------------------

    def storage_stats(self) -> dict[str, Any]:
        """存储占用与构成（API.md 15.5）。"""
        settings = SettingsService(self.db)
        download_dir = settings.download_dir()

        library_size, library_count = self.db.execute(
            select(
                func.coalesce(func.sum(Material.file_size), 0),
                func.count(Material.id),
            )
        ).one()
        library_size = int(library_size or 0)
        library_count = int(library_count or 0)

        temp_size = dir_total_size(config.temp_path)[0]
        cache_size = dir_total_size(config.cache_path)[0]

        disk = disk_usage_info(download_dir)

        category_rows = self.db.execute(
            select(
                Material.category_id,
                Category.name,
                func.coalesce(func.sum(Material.file_size), 0),
                func.count(Material.id),
            )
            .select_from(Material)
            .outerjoin(Category, Category.id == Material.category_id)
            .group_by(Material.category_id, Category.name)
            .order_by(func.coalesce(func.sum(Material.file_size), 0).desc())
        ).all()
        by_category = [
            {
                "id": int(cid) if cid is not None else None,
                "name": str(name) if name else "未分类",
                "size": int(size or 0),
                "count": int(count or 0),
            }
            for cid, name, size, count in category_rows
        ]

        platform_rows = self.db.execute(
            select(Material.platform, func.coalesce(func.sum(Material.file_size), 0))
            .group_by(Material.platform)
            .order_by(func.coalesce(func.sum(Material.file_size), 0).desc())
        ).all()
        by_platform = {str(p or "local"): int(s or 0) for p, s in platform_rows}

        media_rows = self.db.execute(
            select(Material.media_type, func.coalesce(func.sum(Material.file_size), 0))
            .group_by(Material.media_type)
            .order_by(func.coalesce(func.sum(Material.file_size), 0).desc())
        ).all()
        by_media_type = {str(m or "video"): int(s or 0) for m, s in media_rows}

        return {
            "download_dir": str(download_dir),
            "library_size": library_size,
            "library_count": library_count,
            "temp_size": int(temp_size),
            "cache_size": int(cache_size),
            "disk": disk,
            "by_category": by_category,
            "by_platform": by_platform,
            "by_media_type": by_media_type,
        }

    # ------------------------------------------------------------------
    # 15.6 数据清理
    # ------------------------------------------------------------------

    def cleanup(self, payload: Any) -> dict[str, Any]:
        """数据清理（API.md 15.6），默认 dry_run=True。"""
        data = payload_dict(payload)
        raw_targets = data.get("targets") or list(DEFAULT_TARGETS)
        dry_run = bool(data.get("dry_run", True))

        valid = {str(t) for t in CleanupTarget}
        targets: list[str] = []
        for item in raw_targets:
            key = str(item)
            if key not in valid:
                raise validation_error(f"不支持的清理目标：{key}")
            if key not in targets:
                targets.append(key)

        strategy = str(data.get("strategy") or DupStrategy.KEEP_HIGHEST_QUALITY)
        if strategy not in {str(s) for s in DupStrategy}:
            strategy = str(DupStrategy.KEEP_HIGHEST_QUALITY)

        items: list[dict[str, Any]] = []
        for target in targets:
            items.append(self._run_target(target, dry_run, strategy))

        if not dry_run:
            self.db.commit()

        return {
            "dry_run": dry_run,
            "items": items,
            "total_count": sum(int(i["count"]) for i in items),
            "total_bytes": sum(int(i["bytes"]) for i in items),
        }

    # ---------- 各清理目标 ----------

    def _run_target(self, target: str, dry_run: bool, strategy: str) -> dict[str, Any]:
        handlers = {
            CleanupTarget.TEMP: self._clean_temp,
            CleanupTarget.CACHE: self._clean_cache,
            CleanupTarget.ORPHAN_DB: self._clean_orphan_db,
            CleanupTarget.MISSING_FILES: self._clean_missing_files,
            CleanupTarget.DUPLICATES: self._clean_duplicates,
            CleanupTarget.OLD_TASKS: self._clean_old_tasks,
        }
        return handlers[target](dry_run, strategy)

    @staticmethod
    def _dir_files(root: Path) -> list[Path]:
        if not root.exists():
            return []
        return [p for p in root.rglob("*") if p.is_file()]

    def _clean_files(self, root: Path, dry_run: bool, target: str, strategy: str) -> dict[str, Any]:
        """temp / cache：删除目录下所有文件。"""
        files = self._dir_files(root)
        total = 0
        for path in files:
            try:
                total += path.stat().st_size
            except OSError:
                continue
        deleted = 0
        if not dry_run:
            for path in files:
                try:
                    path.unlink()
                    deleted += 1
                except OSError:
                    logger.warning("清理文件失败：%s", path, exc_info=True)
        return {
            "target": target,
            "count": len(files) if dry_run else deleted,
            "bytes": total,
            "description": DESCRIPTIONS[target],
        }

    def _clean_temp(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """临时文件清理。"""
        return self._clean_files(config.temp_path, dry_run, CleanupTarget.TEMP, strategy)

    def _clean_cache(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """缩略图与解析缓存清理。"""
        return self._clean_files(config.cache_path, dry_run, CleanupTarget.CACHE, strategy)

    def _clean_orphan_db(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """库记录存在但物理文件已删除的素材（status=ready）。"""
        rows = self.db.execute(
            select(Material.id, Material.file_path, Material.file_size).where(Material.status == "ready")
        ).all()
        orphan_ids: list[int] = []
        total = 0
        for mid, file_path, file_size in rows:
            if file_path and Path(str(file_path)).exists():
                continue
            orphan_ids.append(int(mid))
            total += int(file_size or 0)

        if not dry_run and orphan_ids:
            self.db.execute(delete(Material).where(Material.id.in_(orphan_ids)))
        self.db.flush()

        return {
            "target": CleanupTarget.ORPHAN_DB,
            "count": len(orphan_ids),
            "bytes": int(total),
            "description": DESCRIPTIONS[CleanupTarget.ORPHAN_DB],
        }

    def _clean_missing_files(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """标记为丢失的素材记录（真删时只删记录，不删文件）。"""
        count, total = self.db.execute(
            select(func.count(Material.id), func.coalesce(func.sum(Material.file_size), 0)).where(
                Material.status == "missing"
            )
        ).one()
        count = int(count or 0)
        if not dry_run and count:
            self.db.execute(delete(Material).where(Material.status == "missing"))
            self.db.flush()
        return {
            "target": CleanupTarget.MISSING_FILES,
            "count": count,
            "bytes": int(total or 0),
            "description": DESCRIPTIONS[CleanupTarget.MISSING_FILES],
        }

    def _pick_keeper(self, rows: list[Material], strategy: str) -> Material:
        """按策略从一组重复素材中选出保留项。"""
        if strategy == DupStrategy.KEEP_EARLIEST:
            return min(rows, key=lambda m: (m.created_at or datetime.min, m.id))
        if strategy == DupStrategy.KEEP_LARGEST:
            return max(rows, key=lambda m: (int(m.file_size or 0), m.id))

        def rank(m: Material) -> tuple[int, int, int]:
            pixels = int(m.width or 0) * int(m.height or 0)
            return (QUALITY_RANK.get(str(m.quality), 0), pixels, int(m.file_size or 0))

        return max(rows, key=rank)

    def _clean_duplicates(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """重复素材：按指纹分组，保留一个，其余仅删除数据库记录（不删除物理文件）。"""
        group_rows = self.db.execute(
            select(Material.fingerprint)
            .where(Material.fingerprint.is_not(None), Material.fingerprint != "", Material.status == "ready")
            .group_by(Material.fingerprint)
            .having(func.count(Material.id) > 1)
        ).all()

        drop_ids: list[int] = []
        bytes_total = 0
        for (fingerprint,) in group_rows:
            rows = list(
                self.db.scalars(select(Material).where(Material.fingerprint == fingerprint)).all()
            )
            if len(rows) < 2:
                continue
            keeper = self._pick_keeper(rows, strategy)
            for item in rows:
                if item.id == keeper.id:
                    continue
                drop_ids.append(item.id)
                bytes_total += int(item.file_size or 0)

        if not dry_run and drop_ids:
            self.db.execute(delete(Material).where(Material.id.in_(drop_ids)))
            self.db.flush()

        return {
            "target": CleanupTarget.DUPLICATES,
            "count": len(drop_ids),
            "bytes": int(bytes_total),
            "description": DESCRIPTIONS[CleanupTarget.DUPLICATES],
        }

    def _clean_old_tasks(self, dry_run: bool, strategy: str) -> dict[str, Any]:
        """超过 system.keep_task_days 的终态任务记录。"""
        keep_days = int(SettingsService(self.db).get("system.keep_task_days") or 30)
        cutoff = datetime.now() - timedelta(days=max(1, keep_days))
        statuses = [str(s) for s in TERMINAL_STATUSES]

        count = int(
            self.db.scalar(
                select(func.count(Task.id)).where(
                    Task.status.in_(statuses),
                    Task.finished_at.is_not(None),
                    Task.finished_at < cutoff,
                )
            )
            or 0
        )
        if not dry_run and count:
            self.db.execute(
                delete(Task).where(
                    Task.status.in_(statuses),
                    Task.finished_at.is_not(None),
                    Task.finished_at < cutoff,
                )
            )
            self.db.flush()

        return {
            "target": CleanupTarget.OLD_TASKS,
            "count": count,
            "bytes": 0,
            "description": f"{keep_days} 天前的历史任务记录",
        }


def get_storage_service(db: Session) -> StorageService:
    return StorageService(db)
