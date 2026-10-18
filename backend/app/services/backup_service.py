"""备份服务：备份记录查询、创建参数预校验与预估、删除。

对应 docs/API.md 第十四章「备份 Backups」。
本模块**不负责真正打包**：打包由任务执行器（app/tasks）根据 task.params 完成。
"""

from __future__ import annotations

import json
import logging
import shutil
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import BackupFormat, BackupScope, ErrorCode
from app.core.errors import AppError, category_not_found, not_found, validation_error
from app.core.response import build_page
from app.core.utils import fmt_dt, validate_target_dir
from app.db.models import Backup, Category, Material
from app.services.category_service import CategoryService, payload_dict
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

VALID_STATUS = {"pending", "queued", "running", "success", "failed", "canceled"}


class BackupService:
    """备份记录读写与创建前校验。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    @staticmethod
    def to_dict(backup: Backup) -> dict[str, Any]:
        """备份出参（API.md 14.2）。category_ids 由 JSON 字符串转 list。"""
        try:
            category_ids = json.loads(backup.category_ids or "[]")
        except (json.JSONDecodeError, TypeError):
            category_ids = []
        if not isinstance(category_ids, list):
            category_ids = []
        return {
            "id": backup.id,
            "task_id": backup.task_id,
            "scope": backup.scope,
            "format": backup.format,
            "category_ids": [int(x) for x in category_ids],
            "target_path": str(backup.target_path) if backup.target_path else None,
            "file_count": int(backup.file_count or 0),
            "total_size": int(backup.total_size or 0),
            "compressed_size": int(backup.compressed_size or 0),
            "status": backup.status,
            "error_message": backup.error_message,
            "is_mock": bool(backup.is_mock),
            "created_at": fmt_dt(backup.created_at),
            "finished_at": fmt_dt(backup.finished_at),
        }

    def list_backups(self, page: int = 1, page_size: int = 20, status: str | None = None) -> dict[str, Any]:
        """分页备份记录（API.md 14.2）。"""
        page = max(1, int(page or 1))
        page_size = min(200, max(1, int(page_size or 20)))
        stmt = select(Backup)
        if status and str(status).strip():
            stmt = stmt.where(Backup.status == str(status).strip())
        stmt = stmt.order_by(Backup.created_at.desc(), Backup.id.desc())

        total = int(self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
        rows = self.db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
        return build_page([self.to_dict(b) for b in rows], total, page, page_size)

    def get(self, bid: int) -> Backup:
        """按 id 取备份记录，不存在抛 10002。"""
        backup = self.db.get(Backup, bid)
        if backup is None:
            raise not_found(f"备份记录不存在：{bid}")
        return backup

    # ------------------------------------------------------------------
    # 创建（供路由创建异步任务）
    # ------------------------------------------------------------------

    def _resolve_category_scope(self, category_ids: list[int]) -> set[int]:
        """scope=categories 时展开为「所选分类及其子孙分类」的 id 集合。"""
        svc = CategoryService(self.db)
        cats = svc.all_categories()
        by_id = {c.id: c for c in cats}
        unknown = [cid for cid in category_ids if cid not in by_id]
        if unknown:
            raise category_not_found(f"分类不存在：{', '.join(str(x) for x in unknown)}")
        result: set[int] = set()
        for cid in category_ids:
            result.update(svc.subtree_ids(cid))
        return result

    def create_task_payload(self, payload: Any, db: Session | None = None) -> dict[str, Any]:
        """校验并生成创建备份任务的参数（API.md 14.1）。

        返回：{backup_id, title, params, estimated_files, estimated_size, status, backup}
        真正打包由任务执行器完成。
        """
        db = db or self.db
        data = payload_dict(payload)

        scope = str(data.get("scope") or BackupScope.ALL)
        if scope not in set(BackupScope):
            raise validation_error(f"scope 取值无效：{scope}")

        category_ids = [int(x) for x in (data.get("category_ids") or [])]
        material_ids = [int(x) for x in (data.get("material_ids") or [])]

        fmt = str(data.get("format") or BackupFormat.ZIP)
        if fmt not in set(BackupFormat):
            raise validation_error(f"format 取值无效：{fmt}")

        compress_level = int(data.get("compress_level") if data.get("compress_level") is not None else 6)
        if not 0 <= compress_level <= 9:
            raise validation_error("compress_level 必须在 0~9 之间")

        # ---- scope 与 id 列表匹配校验 ----
        material_filter = None
        if scope == BackupScope.CATEGORIES:
            if not category_ids:
                raise validation_error("scope=categories 时必须提供 category_ids")
            ids = self._resolve_category_scope(category_ids)
            material_filter = Material.category_id.in_(ids)
        elif scope == BackupScope.MATERIALS:
            if not material_ids:
                raise validation_error("scope=materials 时必须提供 material_ids")
            material_filter = Material.id.in_(material_ids)

        # ---- 目标目录可写性校验 ----
        settings = SettingsService(self.db)
        raw_target = data.get("target_path") or str(settings.backup_dir())
        target = validate_target_dir(str(raw_target), create=True)

        # ---- 预估文件数与体积（用户选择的范围，仅统计就绪素材）----
        est_stmt = select(func.count(Material.id), func.coalesce(func.sum(Material.file_size), 0)).where(
            Material.status == "ready"
        )
        if material_filter is not None:
            est_stmt = est_stmt.where(material_filter)
        estimated_files, estimated_size = self.db.execute(est_stmt).one()
        estimated_files = int(estimated_files or 0)
        estimated_size = int(estimated_size or 0)
        if scope == BackupScope.MATERIALS and estimated_files == 0:
            raise validation_error("所选素材不存在或已丢失，无法备份")

        params: dict[str, Any] = {
            "scope": scope,
            "category_ids": category_ids,
            "material_ids": material_ids,
            "target_path": str(target),
            "format": fmt,
            "include_meta": bool(data.get("include_meta", True)),
            "compress_level": compress_level,
            "skip_duplicate": bool(data.get("skip_duplicate", True)),
            "estimated_files": estimated_files,
            "estimated_size": estimated_size,
        }

        backup = Backup(
            task_id=None,
            scope=scope,
            format=fmt,
            category_ids=json.dumps(category_ids, ensure_ascii=False),
            target_path=str(target),
            file_count=0,
            total_size=0,
            compressed_size=0,
            status="pending",
            is_mock=False,
        )
        self.db.add(backup)
        self.db.flush()
        params["backup_id"] = backup.id
        # 先落库，任务执行器在另一个会话中需要读到该记录
        self.db.commit()

        title = self._build_title(scope, category_ids, estimated_files)
        return {
            "backup": backup,
            "backup_id": backup.id,
            "title": title,
            "params": params,
            "estimated_files": estimated_files,
            "estimated_size": estimated_size,
            "status": "queued",
        }

    def _build_title(self, scope: str, category_ids: list[int], estimated_files: int) -> str:
        if scope == BackupScope.ALL:
            subject = "全部素材"
        elif scope == BackupScope.CATEGORIES:
            names = [
                c.name
                for c in self.db.scalars(select(Category).where(Category.id.in_(category_ids))).all()
            ]
            subject = "、".join(names) if names else f"{len(category_ids)} 个分类"
        else:
            subject = f"{estimated_files} 个素材"
        return f"备份素材：{subject}"

    # ------------------------------------------------------------------
    # 删除
    # ------------------------------------------------------------------

    def delete(self, bid: int, delete_file: bool = False) -> dict[str, Any]:
        """删除备份记录（API.md 14.5），可选同时删除产出文件/目录。"""
        backup = self.get(bid)
        file_deleted = False
        raw = backup.target_path
        if delete_file and raw:
            path = Path(raw)
            try:
                if path.is_file():
                    path.unlink()
                    file_deleted = True
                elif path.is_dir():
                    shutil.rmtree(path, ignore_errors=False)
                    file_deleted = True
            except OSError as exc:
                raise AppError(ErrorCode.BACKUP_FAILED, f"备份文件删除失败：{exc}") from exc

        self.db.delete(backup)
        self.db.commit()
        return {"deleted": True, "file_deleted": file_deleted}


def get_backup_service(db: Session) -> BackupService:
    return BackupService(db)
