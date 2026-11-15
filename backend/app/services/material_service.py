"""素材库服务：入库、检索、标签、批量操作、导入、查重、统计。"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete as sa_delete
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.constants import (
    ErrorCode,
    MediaType,
    Platform,
    QualityCode,
    SUPPORTED_EXTS,
    MaterialStatus,
    guess_media_type,
)
from app.core.errors import AppError, invalid_path, material_not_found, validation_error
from app.core.utils import ensure_dir, fmt_dt, safe_stat_size, unique_path
from app.db.models import Category, DownloadRecord, Material, Tag, material_tags
from app.services import media as media_service
from app.services.fingerprint import compute_fingerprint
from app.services.settings_service import SettingsService
from app.services.tag_service import TagService

logger = logging.getLogger(__name__)


def group_id_for(fingerprint: str) -> str:
    return f"dgrp_{fingerprint[:8]}"


class MaterialService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)

    # ------------------------------------------------------------------
    # 序列化
    # ------------------------------------------------------------------

    def serialize(self, material: Material, *, dup_fingerprints: set[str] | None = None) -> dict[str, Any]:
        """转换为 docs/API.md 4.2 的 Material 结构。"""
        fp = material.fingerprint or ""
        is_dup = fp in dup_fingerprints if dup_fingerprints is not None else False
        return {
            "id": material.id,
            "title": material.title,
            "author": material.author,
            "platform": material.platform,
            "media_type": material.media_type,
            "file_path": material.file_path,
            "file_name": material.file_name,
            "file_size": material.file_size,
            "ext": material.ext,
            "duration": material.duration,
            "width": material.width,
            "height": material.height,
            "quality": material.quality,
            "cover_path": material.cover_path,
            "cover_url": material.cover_url,
            "category_id": material.category_id,
            "category_name": material.category.name if material.category else None,
            "tags": [{"id": t.id, "name": t.name, "color": t.color} for t in material.tags],
            "notes": material.notes or "",
            "source_url": material.source_url,
            "source_id": material.source_id,
            "fingerprint": fp,
            "status": material.status,
            "is_duplicate": is_dup,
            "duplicate_group_id": group_id_for(fp) if is_dup else None,
            "created_at": fmt_dt(material.created_at),
            "updated_at": fmt_dt(material.updated_at),
            "downloaded_at": fmt_dt(material.downloaded_at),
        }

    def serialize_many(self, materials: list[Material]) -> list[dict[str, Any]]:
        dup_fps = self._duplicate_fingerprints([m.fingerprint for m in materials if m.fingerprint])
        return [self.serialize(m, dup_fingerprints=dup_fps) for m in materials]

    def _duplicate_fingerprints(self, fingerprints: list[str]) -> set[str]:
        if not fingerprints:
            return set()
        rows = self.db.execute(
            select(Material.fingerprint)
            .where(Material.fingerprint.in_(set(fingerprints)), Material.fingerprint != "")
            .group_by(Material.fingerprint)
            .having(func.count(Material.id) > 1)
        ).all()
        return {r[0] for r in rows}

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def get(self, material_id: int) -> Material:
        material = self.db.get(Material, material_id)
        if material is None:
            raise material_not_found()
        return material

    def _category_descendants(self, category_id: int) -> list[int]:
        """收集分类及其所有子孙 ID。"""
        result = [category_id]
        frontier = [category_id]
        while frontier:
            rows = self.db.scalars(select(Category.id).where(Category.parent_id.in_(frontier))).all()
            frontier = [r for r in rows if r not in result]
            result.extend(frontier)
        return result

    def list_materials(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        keyword: str | None = None,
        category_id: int | None = None,
        include_subcategory: bool = True,
        tag_ids: list[int] | None = None,
        tag_names: list[str] | None = None,
        media_types: list[str] | None = None,
        platforms: list[str] | None = None,
        author: str | None = None,
        quality: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        min_duration: float | None = None,
        max_duration: float | None = None,
        status: str | None = None,
        only_duplicate: bool = False,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> tuple[list[Material], int, dict[str, Any]]:
        stmt = select(Material).options(selectinload(Material.tags))
        conditions = []

        if keyword:
            like = f"%{keyword.strip()}%"
            tag_subq = (
                select(material_tags.c.material_id)
                .join(Tag, Tag.id == material_tags.c.tag_id)
                .where(Tag.name.like(like))
            )
            conditions.append(
                or_(
                    Material.title.like(like),
                    Material.author.like(like),
                    Material.notes.like(like),
                    Material.id.in_(tag_subq),
                )
            )
        if category_id:
            ids = self._category_descendants(category_id) if include_subcategory else [category_id]
            conditions.append(Material.category_id.in_(ids))
        if tag_ids:
            for tid in tag_ids:  # 多标签 AND 语义
                conditions.append(
                    Material.id.in_(select(material_tags.c.material_id).where(material_tags.c.tag_id == tid))
                )
        elif tag_names:
            for name in tag_names:
                conditions.append(
                    Material.id.in_(
                        select(material_tags.c.material_id)
                        .join(Tag, Tag.id == material_tags.c.tag_id)
                        .where(Tag.name == name)
                    )
                )
        if media_types:
            conditions.append(Material.media_type.in_(media_types))
        if platforms:
            conditions.append(Material.platform.in_(platforms))
        if author:
            conditions.append(Material.author == author)
        if quality:
            conditions.append(Material.quality == quality)
        if start_date:
            conditions.append(Material.created_at >= _parse_date(start_date, end_of_day=False))
        if end_date:
            conditions.append(Material.created_at <= _parse_date(end_date, end_of_day=True))
        if min_duration is not None:
            conditions.append(Material.duration >= min_duration)
        if max_duration is not None:
            conditions.append(Material.duration <= max_duration)
        if status:
            conditions.append(Material.status == status)

        for cond in conditions:
            stmt = stmt.where(cond)

        dup_subq = None
        if only_duplicate:
            dup_subq = (
                select(Material.fingerprint)
                .where(Material.fingerprint != "")
                .group_by(Material.fingerprint)
                .having(func.count(Material.id) > 1)
            )
            stmt = stmt.where(Material.fingerprint.in_(dup_subq))

        # 总数与聚合
        count_stmt = select(func.count(Material.id))
        sum_stmt = select(func.coalesce(func.sum(Material.file_size), 0))
        for cond in conditions:
            count_stmt = count_stmt.where(cond)
            sum_stmt = sum_stmt.where(cond)
        if only_duplicate and dup_subq is not None:
            count_stmt = count_stmt.where(Material.fingerprint.in_(dup_subq))
            sum_stmt = sum_stmt.where(Material.fingerprint.in_(dup_subq))

        total = int(self.db.scalar(count_stmt) or 0)
        total_size = int(self.db.scalar(sum_stmt) or 0)

        sort_column = {
            "created_at": Material.created_at,
            "title": Material.title,
            "file_size": Material.file_size,
            "duration": Material.duration,
            "downloaded_at": Material.downloaded_at,
        }.get(sort_by or "created_at", Material.created_at)
        stmt = stmt.order_by(sort_column.desc() if order == "desc" else sort_column.asc())
        rows = list(self.db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).unique().all())

        facets = {
            "platforms": self._facet_counts(Material.platform, conditions),
            "media_types": self._facet_counts(Material.media_type, conditions),
            "total_size": total_size,
        }
        return rows, total, facets

    def _facet_counts(self, column, conditions: list) -> list[dict[str, Any]]:
        stmt = select(column, func.count(Material.id)).group_by(column)
        for cond in conditions:
            stmt = stmt.where(cond)
        rows = self.db.execute(stmt).all()
        return [{"value": r[0], "count": int(r[1])} for r in rows]

    # ------------------------------------------------------------------
    # 入库
    # ------------------------------------------------------------------

    def create_material(
        self,
        *,
        file_path: str | Path,
        title: str,
        platform: str = Platform.LOCAL,
        media_type: str | None = None,
        author: str = "",
        category_id: int | None = None,
        tags: list[str] | None = None,
        notes: str = "",
        source_url: str | None = None,
        source_id: str | None = None,
        quality: str = QualityCode.ORIGINAL,
        duration: float | None = None,
        width: int | None = None,
        height: int | None = None,
        cover_path: str | None = None,
        cover_url: str | None = None,
        import_mode: str = "copy",
        downloaded_at: datetime | None = None,
        probe: bool = True,
        commit: bool = True,
    ) -> Material:
        path = Path(file_path)
        ext = path.suffix.lower()
        resolved_type = media_type or guess_media_type(ext)
        if resolved_type is None:
            raise AppError(ErrorCode.UNSUPPORTED_MEDIA, f"不支持的文件类型：{ext}")

        size = safe_stat_size(path)
        if probe and media_type != MediaType.IMAGE and size > 0:
            info = media_service.probe(path, self.settings.ffmpeg_path())
            if info:
                duration = duration if duration is not None else info.get("duration")
                width = width if width is not None else info.get("width")
                height = height if height is not None else info.get("height")

        material = Material(
            title=title[:255] or path.stem,
            author=author[:150],
            platform=platform,
            media_type=resolved_type,
            file_path=str(path),
            file_name=path.name,
            file_size=size,
            ext=ext,
            duration=duration,
            width=width,
            height=height,
            quality=quality,
            cover_path=str(cover_path) if cover_path else None,
            cover_url=cover_url,
            category_id=category_id,
            notes=notes,
            source_url=source_url,
            source_id=source_id,
            fingerprint=compute_fingerprint(path, size) if size else "",
            status=MaterialStatus.READY if path.exists() else MaterialStatus.MISSING,
            import_mode=import_mode,
            downloaded_at=downloaded_at or datetime.now(),
        )
        self.db.add(material)

        if tags:
            tag_service = TagService(self.db)
            material.tags = tag_service.get_or_create_many(tags)

        self.db.flush()
        if tags:
            TagService(self.db).refresh_usage_counts([t.id for t in material.tags])
        if commit:
            self.db.commit()
        return material

    def find_by_fingerprint(self, fingerprint: str, *, exclude_id: int | None = None) -> Material | None:
        if not fingerprint:
            return None
        stmt = select(Material).where(Material.fingerprint == fingerprint)
        if exclude_id:
            stmt = stmt.where(Material.id != exclude_id)
        return self.db.scalars(stmt).first()

    # ------------------------------------------------------------------
    # 更新与删除
    # ------------------------------------------------------------------

    def update(self, material_id: int, payload: dict[str, Any], provided: set[str]) -> Material:
        material = self.get(material_id)
        if "title" in provided and payload.get("title") is not None:
            title = str(payload["title"]).strip()
            if not title:
                raise validation_error("标题不能为空")
            material.title = title[:255]
        if "author" in provided and payload.get("author") is not None:
            material.author = str(payload["author"])[:150]
        if "notes" in provided and payload.get("notes") is not None:
            material.notes = str(payload["notes"])[:2000]
        if "category_id" in provided:
            cid = payload.get("category_id")
            if cid is not None and self.db.get(Category, cid) is None:
                raise AppError(ErrorCode.CATEGORY_NOT_FOUND, f"分类不存在：{cid}")
            material.category_id = cid
        if "tag_ids" in provided and payload.get("tag_ids") is not None:
            tags = list(self.db.scalars(select(Tag).where(Tag.id.in_(payload["tag_ids"]))).all())
            material.tags = tags
        elif "tags" in provided and payload.get("tags") is not None:
            material.tags = TagService(self.db).get_or_create_many(payload["tags"])

        material.updated_at = datetime.now()
        self.db.flush()
        TagService(self.db).refresh_usage_counts()
        self.db.commit()
        return material

    def delete(self, material_id: int, *, delete_file: bool = False) -> dict[str, Any]:
        material = self.get(material_id)
        file_deleted = False
        path = Path(material.file_path)
        if delete_file and path.exists():
            try:
                if path.is_file():
                    path.unlink()
                file_deleted = True
            except OSError as exc:  # noqa: BLE001 - 文件占用时仍删除记录
                logger.warning("删除素材文件失败 id=%s err=%s", material_id, exc)
        self.db.delete(material)
        self.db.flush()
        TagService(self.db).refresh_usage_counts()
        self.db.commit()
        # 缩略图缓存按 id 命名，id 会被后续素材复用；不清理会让旧封面串到新素材
        media_service.purge_thumbnail_cache(material_id)
        return {"deleted": True, "file_deleted": file_deleted}

    def batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        ids = payload["ids"]
        action = payload["action"]
        affected = 0
        failed: list[dict[str, Any]] = []

        materials = list(self.db.scalars(select(Material).where(Material.id.in_(ids))).unique().all())
        found = {m.id for m in materials}
        for missing in set(ids) - found:
            failed.append({"id": missing, "reason": "素材不存在"})

        if action == "add_tags":
            tags = list(self.db.scalars(select(Tag).where(Tag.id.in_(payload.get("tag_ids") or []))).all())
            for m in materials:
                existing = {t.id for t in m.tags}
                m.tags = list(m.tags) + [t for t in tags if t.id not in existing]
                affected += 1
        elif action == "remove_tags":
            tag_ids = set(payload.get("tag_ids") or [])
            for m in materials:
                m.tags = [t for t in m.tags if t.id not in tag_ids]
                affected += 1
        elif action == "move_category":
            cid = payload.get("category_id")
            if cid is not None and self.db.get(Category, cid) is None:
                raise AppError(ErrorCode.CATEGORY_NOT_FOUND, f"分类不存在：{cid}")
            for m in materials:
                m.category_id = cid
                m.updated_at = datetime.now()
                affected += 1
        elif action == "delete":
            delete_file = bool(payload.get("delete_file"))
            for m in materials:
                path = Path(m.file_path)
                if delete_file and path.exists():
                    try:
                        path.unlink()
                    except OSError as exc:
                        logger.warning("批量删除文件失败 id=%s err=%s", m.id, exc)
                self.db.delete(m)
                affected += 1
        else:
            raise validation_error(f"不支持的批量操作：{action}")

        self.db.flush()
        TagService(self.db).refresh_usage_counts()
        self.db.commit()
        if action == "delete":
            for m in materials:
                media_service.purge_thumbnail_cache(m.id)
        return {"affected": affected, "failed": failed}

    # ------------------------------------------------------------------
    # 本地导入
    # ------------------------------------------------------------------

    def scan_directory(self, path: str, *, recursive: bool = True, limit: int = 500) -> dict[str, Any]:
        root = Path(path)
        if not root.exists():
            raise invalid_path(f"路径不存在：{path}")
        if root.is_file():
            files = [root]
        else:
            files = [p for p in (root.rglob("*") if recursive else root.glob("*")) if p.is_file()]

        items: list[dict[str, Any]] = []
        supported = 0
        total_size = 0
        duplicated = 0
        for f in files[: limit * 4]:
            ext = f.suffix.lower()
            mtype = guess_media_type(ext)
            size = safe_stat_size(f)
            total_size += size
            is_supported = mtype is not None and ext in SUPPORTED_EXTS
            if is_supported:
                supported += 1
            is_dup = False
            if is_supported:
                fp = compute_fingerprint(f, size)
                is_dup = bool(fp and self.db.scalar(select(Material.id).where(Material.fingerprint == fp)))
                if is_dup:
                    duplicated += 1
            if len(items) < limit:
                items.append(
                    {
                        "path": str(f),
                        "name": f.name,
                        "size": size,
                        "ext": ext,
                        "media_type": mtype,
                        "supported": is_supported,
                        "is_duplicate": is_dup,
                        "duration": None,
                    }
                )

        return {
            "path": str(root),
            "total_files": len(files),
            "supported": supported,
            "unsupported": len(files) - supported,
            "total_size": total_size,
            "duplicated": duplicated,
            "items": items,
            "truncated": len(files) > limit,
        }

    def collect_import_files(self, paths: list[str], *, recursive: bool = True, limit: int = 5000) -> list[Path]:
        """收集待导入文件列表，过滤不支持的类型。"""
        out: list[Path] = []
        for raw in paths:
            p = Path(raw)
            if not p.exists():
                raise invalid_path(f"路径不存在：{raw}")
            if p.is_file():
                if guess_media_type(p.suffix.lower()):
                    out.append(p)
                continue
            candidates = p.rglob("*") if recursive else p.glob("*")
            for f in candidates:
                if f.is_file() and guess_media_type(f.suffix.lower()):
                    out.append(f)
                    if len(out) >= limit:
                        return out
        return out

    def import_one(
        self,
        source: Path,
        *,
        mode: str,
        category_id: int | None,
        tags: list[str],
        skip_duplicate: bool,
        target_dir: Path,
    ) -> Material | None:
        """导入单个文件；命中重复且 skip_duplicate 时返回 None。"""
        size = safe_stat_size(source)
        fp = compute_fingerprint(source, size)
        if skip_duplicate and fp:
            existing = self.find_by_fingerprint(fp)
            if existing:
                logger.debug("导入跳过重复素材：%s", source)
                return None
        final_path = source
        if mode in {"copy", "move"}:
            ensure_dir(target_dir)
            dst = unique_path(target_dir / source.name)
            try:
                if mode == "copy":
                    shutil.copy2(source, dst)
                else:
                    shutil.move(str(source), str(dst))
                final_path = dst
            except OSError as exc:
                raise AppError(ErrorCode.INVALID_PATH, f"导入文件失败：{source.name}（{exc}）") from exc

        material = self.create_material(
            file_path=final_path,
            title=source.stem,
            platform=Platform.LOCAL,
            category_id=category_id,
            tags=tags,
            import_mode=mode,
            commit=False,
        )
        # skip_duplicate 时做落库前复检，堵住「判重→插入」的并发窗口
        if skip_duplicate:
            return self._dedupe_after_flush(material)
        return material

    def _dedupe_after_flush(self, material: Material) -> Material | None:
        """落库前的并发竞态复检。

        判重（import_one 开头的 find_by_fingerprint）与真正 insert 之间存在窗口，
        两个并发导入同一文件会同时通过判重、双双入库（实测 4 线程全部成功，
        同一文件产生 4 条素材）。这里在 flush 之后、commit 之前再查一次，
        把窗口压到最小。无唯一约束可依，无法 100% 消除，但常见竞态已足够。

        返回 None 表示发现重复（调用方按 skip_duplicate 语义处理）。
        """
        if not material.fingerprint or material.id is None:
            return material
        dup_id = self.db.scalar(
            select(Material.id).where(
                Material.fingerprint == material.fingerprint,
                Material.id != material.id,
            )
        )
        if dup_id is None:
            return material
        logger.debug("导入落库前复检发现重复素材（id=%s），丢弃本次插入", dup_id)
        self.db.delete(material)
        self.db.flush()
        return None

    # ------------------------------------------------------------------
    # 校验与统计
    # ------------------------------------------------------------------

    def verify(self, ids: list[int] | None = None) -> dict[str, Any]:
        stmt = select(Material)
        if ids:
            stmt = stmt.where(Material.id.in_(ids))
        rows = list(self.db.scalars(stmt).all())
        missing: list[dict[str, Any]] = []
        marked = 0
        for m in rows:
            if not Path(m.file_path).exists():
                missing.append({"id": m.id, "file_path": m.file_path, "exists": False, "size": 0})
                if m.status != MaterialStatus.MISSING:
                    m.status = MaterialStatus.MISSING
                    marked += 1
            elif m.status == MaterialStatus.MISSING:
                m.status = MaterialStatus.READY
        self.db.commit()
        return {"checked": len(rows), "missing": missing, "marked": marked}

    def authors(self, *, keyword: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        stmt = select(Material.author, func.count(Material.id)).where(Material.author != "").group_by(Material.author)
        if keyword:
            stmt = stmt.where(Material.author.like(f"%{keyword}%"))
        stmt = stmt.order_by(func.count(Material.id).desc()).limit(limit)
        return [{"name": r[0], "count": int(r[1])} for r in self.db.execute(stmt).all()]

    def stats(self) -> dict[str, Any]:
        total = int(self.db.scalar(select(func.count(Material.id))) or 0)
        total_size = int(self.db.scalar(select(func.coalesce(func.sum(Material.file_size), 0))) or 0)
        total_duration = float(self.db.scalar(select(func.coalesce(func.sum(Material.duration), 0.0))) or 0.0)

        def _group(column) -> dict[str, int]:
            rows = self.db.execute(select(column, func.count(Material.id)).group_by(column)).all()
            return {str(r[0]): int(r[1]) for r in rows if r[0] is not None}

        dup_rows = self.db.execute(
            select(Material.fingerprint, func.count(Material.id), func.sum(Material.file_size))
            .where(Material.fingerprint != "")
            .group_by(Material.fingerprint)
            .having(func.count(Material.id) > 1)
        ).all()
        duplicate_count = sum(int(r[1]) - 1 for r in dup_rows)
        duplicate_wasted = sum(int(r[2] or 0) - int(r[2] or 0) // int(r[1]) for r in dup_rows)

        missing_count = int(
            self.db.scalar(select(func.count(Material.id)).where(Material.status == MaterialStatus.MISSING)) or 0
        )

        top_tags = self.db.execute(
            select(Tag.id, Tag.name, Tag.color, func.count(material_tags.c.material_id))
            .join(material_tags, material_tags.c.tag_id == Tag.id)
            .group_by(Tag.id)
            .order_by(func.count(material_tags.c.material_id).desc())
            .limit(10)
        ).all()

        return {
            "total": total,
            "total_size": total_size,
            "total_duration": round(total_duration, 3),
            "by_media_type": _group(Material.media_type),
            "by_platform": _group(Material.platform),
            "by_quality": _group(Material.quality),
            "duplicate_count": duplicate_count,
            "duplicate_wasted_bytes": duplicate_wasted,
            "missing_count": missing_count,
            "top_tags": [{"id": r[0], "name": r[1], "count": int(r[3])} for r in top_tags],
        }

    def category_counts(self) -> dict[int, int]:
        rows = self.db.execute(
            select(Material.category_id, func.count(Material.id))
            .where(Material.status == MaterialStatus.READY)
            .group_by(Material.category_id)
        ).all()
        return {int(r[0]): int(r[1]) for r in rows if r[0] is not None}

    # ------------------------------------------------------------------
    # 目标目录与文件名
    # ------------------------------------------------------------------

    def resolve_target_dir(
        self,
        *,
        platform: str | None = None,
        media_type: str | None = None,
        category_id: int | None = None,
        save_dir: str | None = None,
    ) -> Path:
        """按设置决定落盘目录：自定义目录 > 平台分类 > 分类子目录。"""
        if save_dir:
            base = Path(save_dir).expanduser()
        else:
            base = self.settings.download_dir().expanduser()

        if self.settings.get("storage.organize_by_platform", True) and platform in {Platform.BILIBILI, Platform.DOUYIN}:
            base = base / ("B站素材" if platform == Platform.BILIBILI else "抖音素材")

        if media_type == MediaType.AUDIO:
            base = base / "音频素材"
        elif media_type == MediaType.IMAGE:
            base = base / "封面素材"

        if self.settings.get("storage.category_subdir", True) and category_id:
            category = self.db.get(Category, category_id)
            if category is not None and not category.is_virtual:
                base = base / category.name

        return ensure_dir(base)

    def default_category_for(self, platform: str | None, media_type: str | None) -> int | None:
        """按平台/类型选择默认归档分类。

        API.md 4.7：本地导入素材默认归档到「自用素材」，因此兜底值为 `personal`
        （`output` 工具产出仅由工具任务显式指定，不能作为默认值）。
        """
        slug = "personal"
        if media_type == MediaType.AUDIO:
            slug = "audio"
        elif media_type == MediaType.IMAGE:
            slug = "cover"
        elif platform == Platform.BILIBILI:
            slug = "bilibili-video"
        elif platform == Platform.DOUYIN:
            slug = "douyin-video"
        elif platform == Platform.LOCAL:
            slug = "personal"

        category = self.db.scalars(select(Category).where(Category.slug == slug)).first()
        return category.id if category else None


def _parse_date(value: str, *, end_of_day: bool) -> datetime:
    """兼容旧调用点，实际实现见 core.utils.parse_date。"""
    from app.core.utils import parse_date

    return parse_date(value, end_of_day=end_of_day)
