"""重复素材检测与清理服务（PRD 3.2.1-6、3.4-3）。

基于 fingerprint 分组，不读全文件；策略决定「推荐保留」哪一条。
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import QUALITY_RANK, DupStrategy
from app.core.errors import material_not_found, validation_error
from app.core.utils import fmt_dt
from app.db.models import Material, Tag
from app.services.material_service import MaterialService, group_id_for
from app.services.tag_service import TagService

logger = logging.getLogger(__name__)


class DedupService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.materials = MaterialService(db)

    # ------------------------------------------------------------------
    # 分组查询
    # ------------------------------------------------------------------

    def scan_summary(self) -> dict[str, Any]:
        rows = self.db.execute(
            select(Material.fingerprint, func.count(Material.id), func.sum(Material.file_size))
            .where(Material.fingerprint != "")
            .group_by(Material.fingerprint)
            .having(func.count(Material.id) > 1)
        ).all()
        group_count = len(rows)
        duplicate_count = sum(int(r[1]) - 1 for r in rows)
        wasted = sum(int(r[2] or 0) - int(r[2] or 0) // int(r[1]) for r in rows)
        return {"group_count": group_count, "duplicate_count": duplicate_count, "wasted_bytes": wasted}

    def list_groups(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        strategy: str = DupStrategy.KEEP_HIGHEST_QUALITY,
    ) -> dict[str, Any]:
        group_rows = self.db.execute(
            select(Material.fingerprint)
            .where(Material.fingerprint != "")
            .group_by(Material.fingerprint)
            .having(func.count(Material.id) > 1)
            .order_by(func.count(Material.id).desc())
        ).all()
        fingerprints = [r[0] for r in group_rows]
        total = len(fingerprints)

        start = (page - 1) * page_size
        page_fps = fingerprints[start : start + page_size]

        items: list[dict[str, Any]] = []
        total_wasted = 0
        if page_fps:
            rows = list(
                self.db.scalars(select(Material).where(Material.fingerprint.in_(page_fps))).unique().all()
            )
            grouped: dict[str, list[Material]] = {}
            for m in rows:
                grouped.setdefault(m.fingerprint, []).append(m)

            for fp in page_fps:
                members = grouped.get(fp, [])
                if len(members) < 2:
                    continue
                keep = self._pick_keeper(members, strategy)
                wasted = sum(m.file_size for m in members if m.id != keep.id)
                items.append(
                    {
                        "group_id": group_id_for(fp),
                        "fingerprint": fp,
                        "count": len(members),
                        "wasted_bytes": wasted,
                        "recommended_keep_id": keep.id,
                        "materials": [
                            {
                                "id": m.id,
                                "title": m.title,
                                "file_path": m.file_path,
                                "file_size": m.file_size,
                                "width": m.width,
                                "height": m.height,
                                "quality": m.quality,
                                "created_at": fmt_dt(m.created_at),
                                "recommended_keep": m.id == keep.id,
                            }
                            for m in sorted(members, key=lambda x: x.id)
                        ],
                    }
                )
                total_wasted += wasted

        return {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": math.ceil(total / page_size) if page_size else 0,
            "total_wasted_bytes": total_wasted,
        }

    @staticmethod
    def _pick_keeper(members: list[Material], strategy: str) -> Material:
        if strategy == DupStrategy.KEEP_LARGEST:
            return max(members, key=lambda m: (m.file_size, m.id))
        if strategy == DupStrategy.KEEP_EARLIEST:
            return min(members, key=lambda m: (m.created_at, m.id))
        # 默认：保留最高清晰度，其次分辨率、体积
        return max(
            members,
            key=lambda m: (
                QUALITY_RANK.get(m.quality, 0),
                (m.width or 0) * (m.height or 0),
                m.file_size,
            ),
        )

    # ------------------------------------------------------------------
    # 合并与清理
    # ------------------------------------------------------------------

    def merge(self, payload: dict[str, Any]) -> dict[str, Any]:
        keep_id = payload["keep_id"]
        remove_ids = [rid for rid in payload["remove_ids"] if rid != keep_id]
        if not remove_ids:
            raise validation_error("remove_ids 不能为空")

        keep = self.db.get(Material, keep_id)
        if keep is None:
            raise material_not_found(f"保留素材不存在：{keep_id}")

        delete_files = bool(payload.get("delete_files"))
        merge_tags = payload.get("merge_tags", True)
        tag_service = TagService(self.db)

        removed = 0
        freed = 0
        merged_tag_ids: set[int] = set()
        for rid in remove_ids:
            target = self.db.get(Material, rid)
            if target is None:
                continue
            if merge_tags:
                existing = {t.id for t in keep.tags}
                keep.tags = list(keep.tags) + [t for t in target.tags if t.id not in existing]
                merged_tag_ids.update(t.id for t in target.tags)
                if target.notes and target.notes not in (keep.notes or ""):
                    keep.notes = f"{keep.notes}\n{target.notes}".strip()[:2000]
            if delete_files:
                path = Path(target.file_path)
                try:
                    if path.exists():
                        path.unlink()
                except OSError as exc:  # noqa: BLE001
                    logger.warning("删除重复文件失败 id=%s err=%s", rid, exc)
            freed += target.file_size
            self.db.delete(target)
            removed += 1

        self.db.flush()
        tag_service.refresh_usage_counts()
        self.db.commit()

        merged_tag_names: set[str] = set()
        if merged_tag_ids:
            merged_tag_names = {
                t.name for t in self.db.scalars(select(Tag).where(Tag.id.in_(merged_tag_ids))).all()
            }

        return {
            "kept_id": keep_id,
            "removed_count": removed,
            "freed_bytes": freed,
            "merged_tags": sorted(merged_tag_names),
        }

    def clean(self, payload: dict[str, Any]) -> dict[str, Any]:
        """一键清理，dry_run=True 时只预演。"""
        strategy = payload.get("strategy", DupStrategy.KEEP_HIGHEST_QUALITY)
        scope = payload.get("scope", "all")
        category_id = payload.get("category_id")
        delete_files = bool(payload.get("delete_files"))
        dry_run = payload.get("dry_run", True)

        stmt = select(Material.fingerprint).where(Material.fingerprint != "")
        if scope == "category" and category_id:
            ids = self.materials._category_descendants(category_id)
            stmt = stmt.where(Material.category_id.in_(ids))
        elif scope == "ids" and payload.get("ids"):
            stmt = stmt.where(Material.id.in_(payload["ids"]))

        dup_fps = [
            r[0]
            for r in self.db.execute(
                stmt.group_by(Material.fingerprint).having(func.count(Material.id) > 1)
            ).all()
        ]

        items: list[dict[str, Any]] = []
        will_remove = 0
        will_free = 0
        for fp in dup_fps:
            members = list(self.db.scalars(select(Material).where(Material.fingerprint == fp)).all())
            if len(members) < 2:
                continue
            keep = self._pick_keeper(members, strategy)
            remove_ids = [m.id for m in members if m.id != keep.id]
            freed = sum(m.file_size for m in members if m.id != keep.id)
            items.append({"keep_id": keep.id, "remove_ids": remove_ids, "freed_bytes": freed})
            will_remove += len(remove_ids)
            will_free += freed

            if not dry_run:
                for rid in remove_ids:
                    target = self.db.get(Material, rid)
                    if target is None:
                        continue
                    if delete_files:
                        path = Path(target.file_path)
                        try:
                            if path.exists():
                                path.unlink()
                        except OSError as exc:  # noqa: BLE001
                            logger.warning("清理重复文件失败 id=%s err=%s", rid, exc)
                    self.db.delete(target)

        if not dry_run:
            self.db.commit()

        return {
            "dry_run": dry_run,
            "group_count": len(items),
            "will_remove": will_remove,
            "will_free_bytes": will_free,
            "items": items,
        }
