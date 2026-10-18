"""下载服务：创建下载任务、下载记录管理、失败重试（PRD 3.1）。"""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import (
    ACTIVE_STATUSES,
    BATCH_DOWNLOAD_MAX,
    ErrorCode,
    MediaType,
    Platform,
    QualityCode,
    TaskStatus,
    TaskType,
)
from app.core.errors import AppError, not_found, path_not_writable
from app.core.utils import fmt_dt, open_in_explorer, validate_target_dir
from app.db.models import DownloadRecord, Material
from app.services.material_service import MaterialService
from app.services.parse_service import ParseService
from app.services.parsers.base import ParseItem, ParseResult
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

logger = logging.getLogger(__name__)


class DownloadService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)
        self.parse_service = ParseService(db)
        self.materials = MaterialService(db)
        self.tasks = TaskService(db)

    # ------------------------------------------------------------------
    # 创建下载
    # ------------------------------------------------------------------

    def create_downloads(self, items: list[dict[str, Any]], defaults: dict[str, Any] | None = None) -> dict[str, Any]:
        if not items:
            raise AppError(ErrorCode.VALIDATION_ERROR, "下载列表不能为空")
        if len(items) > BATCH_DOWNLOAD_MAX:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"单次最多 {BATCH_DOWNLOAD_MAX} 条链接")

        defaults = defaults or {}
        task_ids: list[str] = []
        briefs: list[dict[str, Any]] = []
        first_position = 0

        for raw in items:
            merged = {**defaults, **{k: v for k, v in raw.items() if v is not None}}
            created = self._create_one(merged)
            for task in created:
                task_ids.append(task.id)
                briefs.append(
                    {
                        "id": task.id,
                        "type": task.type,
                        "status": task.status,
                        "title": task.title,
                        "ref_id": task.ref_id,
                    }
                )
                if not first_position:
                    first_position = self.tasks.queue_position(task)

        self.db.commit()
        return {
            "task_ids": task_ids,
            "tasks": briefs,
            "total": len(task_ids),
            "queue_position": first_position,
        }

    def _create_one(self, params: dict[str, Any]) -> list[Any]:
        """解析一条链接并生成 1~N 个下载任务。"""
        parse_token = params.get("parse_token")
        url = params.get("url")

        if parse_token:
            result = self.parse_service.resolve_token(parse_token)
            url = result.url
        elif url:
            result, _reason = self.parse_service.parse(url, expand_collection=True)
        else:
            raise AppError(ErrorCode.VALIDATION_ERROR, "url 与 parse_token 至少提供一个")

        media_type = params.get("media_type") or self.settings.get("download.default_media_type", MediaType.VIDEO)
        quality = params.get("quality") or self.settings.get("download.default_quality", QualityCode.ORIGINAL)
        tags = list(params.get("tags") or [])
        save_dir = params.get("save_dir")
        naming_template = params.get("naming_template") or self.settings.naming_template()
        auto_add = params.get("auto_add_to_library")
        if auto_add is None:
            auto_add = bool(self.settings.get("download.auto_add_to_library", True))

        category_id = params.get("category_id")
        if category_id is None:
            category_id = self.materials.default_category_for(result.platform, media_type)

        if save_dir:
            validate_target_dir(str(save_dir), create=True)

        selected = self._select_items(result, params.get("collection"))
        if not selected:
            raise AppError(ErrorCode.VALIDATION_ERROR, "未选择任何要下载的分集")

        parent_task_id: str | None = None
        created_tasks: list[Any] = []

        if len(selected) > 1:
            parent = self.tasks.create_task(
                type_=TaskType.DOWNLOAD,
                title=f"合集下载：{result.title}（{len(selected)} 个）",
                params={"url": result.url, "collection": True, "count": len(selected)},
                parent_task_id=None,
            )
            parent_task_id = parent.id
            self.tasks.transition(parent, TaskStatus.RUNNING, force=True)
            self.db.flush()
            created_tasks.append(parent)  # 父任务同样出现在返回的 task_ids 中

        for item in selected:
            record = DownloadRecord(
                url=result.url,
                platform=result.platform,
                content_id=result.content_id,
                title=item.title,
                author=result.author_name,
                media_type=media_type,
                quality="",
                requested_quality=quality,
                status=TaskStatus.PENDING,
                category_id=category_id,
                tag_names=json.dumps(tags, ensure_ascii=False),
                params=json.dumps(
                    {
                        "url": item.url,
                        "media_type": media_type,
                        "quality": quality,
                        "category_id": category_id,
                        "tags": tags,
                        "save_dir": save_dir,
                        "naming_template": naming_template,
                        "auto_add_to_library": auto_add,
                        "platform": result.platform,
                        "content_id": result.content_id,
                        "item_id": item.item_id,
                        "item_index": item.index,
                        "item_title": item.title,
                        "author": result.author_name,
                        "cover_url": item.cover_url or result.cover_url,
                        "duration": item.duration,
                        "is_collection": result.is_collection,
                        # 平台内部标识（如 B站 bvid/cid），供下载阶段直连取流
                        "item_extra": dict(item.extra or {}),
                    },
                    ensure_ascii=False,
                ),
                is_mock=result.is_mock,
            )
            self.db.add(record)
            self.db.flush()

            label = f"下载：{item.title}" if not result.is_collection else f"下载：{item.title}"
            task = self.tasks.create_task(
                type_=TaskType.DOWNLOAD,
                title=label,
                params=json.loads(record.params),
                ref_id=record.id,
                parent_task_id=parent_task_id,
                is_mock=result.is_mock,
                max_retries=self.settings.retry_times(),
            )
            record.task_id = task.id
            self.db.flush()

            self.tasks.enqueue(task)
            created_tasks.append(task)

        return created_tasks

    @staticmethod
    def _select_items(result: ParseResult, collection: dict[str, Any] | None) -> list[ParseItem]:
        if not result.items:
            return []
        if not result.is_collection:
            return [result.items[0]]

        if collection and collection.get("all") is False:
            indexes = set(collection.get("indexes") or [])
            picked = [i for i in result.items if i.index in indexes]
            return picked
        return list(result.items)

    # ------------------------------------------------------------------
    # 记录查询
    # ------------------------------------------------------------------

    def serialize(self, record: DownloadRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "task_id": record.task_id,
            "url": record.url,
            "platform": record.platform,
            "content_id": record.content_id,
            "title": record.title,
            "author": record.author,
            "media_type": record.media_type,
            "quality": record.quality,
            "requested_quality": record.requested_quality,
            "status": record.status,
            "progress": record.progress,
            "file_path": record.file_path,
            "file_size": record.file_size,
            "duration": record.duration,
            "retry_count": record.retry_count,
            "error_code": record.error_code,
            "error_message": record.error_message,
            "material_id": record.material_id,
            "is_mock": record.is_mock,
            "created_at": fmt_dt(record.created_at),
            "finished_at": fmt_dt(record.finished_at),
        }

    def get(self, record_id: int) -> DownloadRecord:
        record = self.db.get(DownloadRecord, record_id)
        if record is None:
            raise not_found(f"下载记录不存在：{record_id}")
        return record

    def list_records(
        self,
        *,
        page: int = 1,
        page_size: int = 20,
        statuses: list[str] | None = None,
        platform: str | None = None,
        media_type: str | None = None,
        keyword: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        sort_by: str = "created_at",
        order: str = "desc",
    ) -> tuple[list[DownloadRecord], int]:
        from app.services.material_service import _parse_date

        conditions = []
        if statuses:
            conditions.append(DownloadRecord.status.in_(statuses))
        if platform:
            conditions.append(DownloadRecord.platform == platform)
        if media_type:
            conditions.append(DownloadRecord.media_type == media_type)
        if keyword:
            like = f"%{keyword.strip()}%"
            conditions.append(
                DownloadRecord.title.like(like) | DownloadRecord.author.like(like) | DownloadRecord.url.like(like)
            )
        if start_date:
            conditions.append(DownloadRecord.created_at >= _parse_date(start_date, end_of_day=False))
        if end_date:
            conditions.append(DownloadRecord.created_at <= _parse_date(end_date, end_of_day=True))

        stmt = select(DownloadRecord)
        count_stmt = select(func.count(DownloadRecord.id))
        for cond in conditions:
            stmt = stmt.where(cond)
            count_stmt = count_stmt.where(cond)

        total = int(self.db.scalar(count_stmt) or 0)
        column = {
            "created_at": DownloadRecord.created_at,
            "finished_at": DownloadRecord.finished_at,
            "file_size": DownloadRecord.file_size,
            "title": DownloadRecord.title,
        }.get(sort_by, DownloadRecord.created_at)
        stmt = stmt.order_by(column.desc() if order == "desc" else column.asc())
        rows = list(self.db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all())
        return rows, total

    def summary(self) -> dict[str, Any]:
        rows = self.db.execute(
            select(DownloadRecord.status, func.count(DownloadRecord.id)).group_by(DownloadRecord.status)
        ).all()
        counts = {r[0]: int(r[1]) for r in rows}
        total = sum(counts.values())
        success = counts.get(TaskStatus.SUCCESS, 0)
        failed = counts.get(TaskStatus.FAILED, 0)
        running = counts.get(TaskStatus.RUNNING, 0) + counts.get(TaskStatus.QUEUED, 0) + counts.get(TaskStatus.PENDING, 0)

        by_platform_rows = self.db.execute(
            select(DownloadRecord.platform, func.count(DownloadRecord.id)).group_by(DownloadRecord.platform)
        ).all()
        total_size = int(self.db.scalar(select(func.coalesce(func.sum(DownloadRecord.file_size), 0))) or 0)

        finished = success + failed
        return {
            "total": total,
            "success": success,
            "failed": failed,
            "running": running,
            "canceled": counts.get(TaskStatus.CANCELED, 0),
            "success_rate": round(success / finished * 100, 1) if finished else 0.0,
            "total_size": total_size,
            "by_platform": {str(r[0]): int(r[1]) for r in by_platform_rows if r[0]},
        }

    # ------------------------------------------------------------------
    # 记录操作
    # ------------------------------------------------------------------

    def retry(self, record_id: int) -> dict[str, Any]:
        record = self.get(record_id)
        if record.status in ACTIVE_STATUSES:
            raise AppError(ErrorCode.INVALID_TASK_STATE, "该下载仍在进行中，无需重试")

        params = json.loads(record.params or "{}")
        if not params.get("url"):
            raise AppError(ErrorCode.VALIDATION_ERROR, "该记录缺少原始参数，无法重试")

        record.retry_count = 0
        record.error_code = None
        record.error_message = None
        record.status = TaskStatus.QUEUED
        record.progress = 0.0
        record.finished_at = None
        record.is_mock = False
        self.db.flush()

        task = self.tasks.create_and_enqueue(
            type_=TaskType.DOWNLOAD,
            title=f"重新下载：{record.title}",
            params=params,
            ref_id=record.id,
            max_retries=self.settings.retry_times(),
        )
        record.task_id = task.id
        self.db.commit()
        return {"task_id": task.id, "status": task.status}

    def open_folder(self, record_id: int) -> dict[str, Any]:
        record = self.get(record_id)
        if not record.file_path:
            raise AppError(ErrorCode.FILE_MISSING, "该记录没有关联的本地文件")
        opened = open_in_explorer(record.file_path, select=True)
        return {"opened": opened, "path": record.file_path}

    def add_to_library(self, record_id: int) -> dict[str, Any]:
        record = self.get(record_id)
        if record.material_id:
            return {"material_id": record.material_id}
        if not record.file_path or not Path(record.file_path).exists():
            raise AppError(ErrorCode.FILE_MISSING, "下载文件不存在，无法入库")

        tags = json.loads(record.tag_names or "[]")
        material = self.materials.create_material(
            file_path=record.file_path,
            title=record.title,
            platform=record.platform or Platform.LOCAL,
            media_type=record.media_type,
            author=record.author,
            category_id=record.category_id,
            tags=tags,
            source_url=record.url,
            source_id=record.content_id,
            quality=record.quality or QualityCode.ORIGINAL,
            duration=record.duration,
            downloaded_at=record.created_at,
        )
        record.material_id = material.id
        self.db.commit()
        return {"material_id": material.id}

    def delete(self, record_id: int, *, delete_file: bool = False) -> dict[str, Any]:
        record = self.get(record_id)
        file_deleted = False
        if delete_file and record.file_path:
            path = Path(record.file_path)
            try:
                if path.exists():
                    path.unlink()
                    file_deleted = True
            except OSError as exc:  # noqa: BLE001
                logger.warning("删除下载文件失败 id=%s err=%s", record_id, exc)
        self.db.delete(record)
        self.db.commit()
        return {"deleted": True, "file_deleted": file_deleted}

    def batch_delete(self, ids: list[int], *, delete_file: bool = False) -> dict[str, Any]:
        rows = list(self.db.scalars(select(DownloadRecord).where(DownloadRecord.id.in_(ids))).all())
        file_deleted = 0
        for record in rows:
            if delete_file and record.file_path:
                path = Path(record.file_path)
                try:
                    if path.exists():
                        path.unlink()
                        file_deleted += 1
                except OSError:
                    pass
            self.db.delete(record)
        self.db.commit()
        return {"deleted_count": len(rows), "file_deleted_count": file_deleted}
