"""标签服务：列表/热门/增删改/合并，以及供其他模块复用的 get_or_create_many。

对应 docs/API.md 第十二章「标签 Tags」，以及 4.6 Tag 数据模型。
名称唯一且不区分大小写，长度 1~20；`use_count` 以 material_tags 关联表为准实时校准。
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, func, insert, select
from sqlalchemy.orm import Session

from app.core.constants import ErrorCode
from app.core.errors import AppError, not_found, validation_error
from app.core.response import build_page
from app.core.utils import fmt_dt
from app.db.models import Tag, material_tags
from app.services.category_service import payload_dict

logger = logging.getLogger(__name__)

MAX_NAME_LENGTH = 20
DEFAULT_COLOR = "#4C8DFF"
SORT_CHOICES = {"usage", "name", "created_at"}


class TagService:
    """标签读写。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    @staticmethod
    def to_dict(tag: Tag) -> dict[str, Any]:
        """标签出参（API.md 4.6）。"""
        return {
            "id": tag.id,
            "name": tag.name,
            "color": tag.color,
            "use_count": int(tag.use_count or 0),
            "created_at": fmt_dt(tag.created_at),
        }

    def _find_by_name(self, name: str, exclude_id: int | None = None) -> Tag | None:
        """不区分大小写的名称查询。"""
        stmt = select(Tag).where(func.lower(Tag.name) == name.lower())
        if exclude_id is not None:
            stmt = stmt.where(Tag.id != exclude_id)
        return self.db.scalars(stmt).first()

    def _ensure_name(self, name: str) -> str:
        cleaned = str(name or "").strip()
        if not cleaned:
            raise validation_error("标签名称不能为空")
        if len(cleaned) > MAX_NAME_LENGTH:
            raise validation_error(f"标签名称最长 {MAX_NAME_LENGTH} 个字符")
        return cleaned

    def get(self, tid: int) -> Tag:
        """按 id 取标签，不存在抛 10002。"""
        tag = self.db.get(Tag, tid)
        if tag is None:
            raise not_found(f"标签不存在：{tid}")
        return tag

    def _binding_count(self, tag_ids: list[int]) -> dict[int, int]:
        """关联表实际绑定数。"""
        if not tag_ids:
            return {}
        stmt = (
            select(material_tags.c.tag_id, func.count(material_tags.c.material_id))
            .where(material_tags.c.tag_id.in_(tag_ids))
            .group_by(material_tags.c.tag_id)
        )
        return {int(tid): int(n) for tid, n in self.db.execute(stmt).all()}

    def refresh_usage_counts(self, tag_ids: list[int] | None = None) -> None:
        """按关联表重算 use_count（合并、解绑、素材变更后调用）。

        `tag_ids` 为空表示刷新全部标签（供素材/查重模块直接调用）。
        """
        if tag_ids is None:
            tag_ids = [int(i) for i in self.db.scalars(select(Tag.id)).all()]
        if not tag_ids:
            return
        counts = self._binding_count(tag_ids)
        tags = self.db.scalars(select(Tag).where(Tag.id.in_(tag_ids))).all()
        for tag in tags:
            tag.use_count = counts.get(tag.id, 0)
        self.db.flush()

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def list(self, keyword: str | None = None, sort: str = "usage", page: int = 1, page_size: int = 20) -> dict[str, Any]:
        """分页标签列表（API.md 12.1）。"""
        page = max(1, int(page or 1))
        page_size = min(200, max(1, int(page_size or 20)))
        sort = sort if sort in SORT_CHOICES else "usage"

        base = select(Tag)
        if keyword and str(keyword).strip():
            base = base.where(Tag.name.like(f"%{str(keyword).strip()}%"))
        if sort == "name":
            base = base.order_by(Tag.name.asc(), Tag.id.asc())
        elif sort == "created_at":
            base = base.order_by(Tag.created_at.desc(), Tag.id.desc())
        else:
            base = base.order_by(Tag.use_count.desc(), Tag.id.asc())

        total = int(self.db.scalar(select(func.count()).select_from(base.subquery())) or 0)
        rows = self.db.scalars(base.offset((page - 1) * page_size).limit(page_size)).all()
        items = [self.to_dict(t) for t in rows]
        return build_page(items, total, page, page_size)

    def hot(self, limit: int = 20) -> dict[str, Any]:
        """热门标签（API.md 12.2）。"""
        limit = min(100, max(1, int(limit or 20)))
        stmt = select(Tag).order_by(Tag.use_count.desc(), Tag.id.asc()).limit(limit)
        rows = self.db.scalars(stmt).all()
        return {"items": [self.to_dict(t) for t in rows]}

    # ------------------------------------------------------------------
    # 写操作
    # ------------------------------------------------------------------

    def create(self, payload: Any) -> dict[str, Any]:
        """新建标签（API.md 12.3）。名称不区分大小写唯一。"""
        data = payload_dict(payload)
        name = self._ensure_name(data.get("name"))
        if self._find_by_name(name) is not None:
            raise AppError(ErrorCode.TAG_CONFLICT, f"标签「{name}」已存在")
        tag = Tag(name=name, color=str(data.get("color") or DEFAULT_COLOR), use_count=0)
        self.db.add(tag)
        self.db.commit()
        return self.to_dict(tag)

    def update(self, tid: int, payload: Any) -> dict[str, Any]:
        """更新标签（API.md 12.4）。"""
        tag = self.get(tid)
        data = payload_dict(payload)
        name = data.get("name")
        if name is not None:
            name = self._ensure_name(name)
            if name != tag.name and self._find_by_name(name, exclude_id=tid) is not None:
                raise AppError(ErrorCode.TAG_CONFLICT, f"标签「{name}」已存在")
            tag.name = name
        if data.get("color"):
            tag.color = str(data["color"])
        self.db.commit()
        return self.to_dict(tag)

    def delete(self, tid: int) -> dict[str, Any]:
        """删除标签（API.md 12.5），返回解绑数量。关联表由外键级联清理。"""
        tag = self.get(tid)
        unbound = self._binding_count([tid]).get(tid, 0)
        self.db.delete(tag)
        self.db.commit()
        return {"deleted": True, "unbound_count": unbound}

    def merge(self, source_ids: Any, target_id: int) -> dict[str, Any]:
        """标签合并（API.md 12.6）。把来源标签的素材绑定迁移到目标标签后删除来源。"""
        target = self.get(int(target_id))
        sources = [int(x) for x in (source_ids or [])]
        sources = [x for x in dict.fromkeys(sources) if x != target.id]
        if not sources:
            raise validation_error("请至少指定一个与目标标签不同的来源标签")

        found = {t.id for t in self.db.scalars(select(Tag).where(Tag.id.in_(sources))).all()}
        missing = [x for x in sources if x not in found]
        if missing:
            raise not_found(f"标签不存在：{', '.join(str(x) for x in missing)}")

        source_material_ids = list(
            dict.fromkeys(
                self.db.scalars(
                    select(material_tags.c.material_id).where(material_tags.c.tag_id.in_(sources))
                ).all()
            )
        )
        bound = set(
            self.db.scalars(
                select(material_tags.c.material_id).where(material_tags.c.tag_id == target.id)
            ).all()
        )
        new_ids = [mid for mid in source_material_ids if mid not in bound]
        if new_ids:
            self.db.execute(
                insert(material_tags),
                [{"material_id": mid, "tag_id": target.id} for mid in new_ids],
            )

        self.db.execute(delete(material_tags).where(material_tags.c.tag_id.in_(sources)))
        self.db.execute(delete(Tag).where(Tag.id.in_(sources)))
        self.db.flush()
        self.refresh_usage_counts([target.id])
        self.db.commit()

        return {"merged": len(sources), "moved_bindings": len(new_ids), "target_id": target.id}

    # ------------------------------------------------------------------
    # 供其他模块调用
    # ------------------------------------------------------------------

    def get_or_create_many(self, names: list[str]) -> list[Tag]:
        """按名称批量获取或创建标签（素材导入/下载入库复用）。

        自动 trim、去重（不区分大小写）；空白或超过 20 字的名称记录日志后跳过。
        """
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in names or []:
            name = str(raw or "").strip()
            if not name:
                continue
            if len(name) > MAX_NAME_LENGTH:
                logger.warning("标签名称超长已跳过：%s", name)
                continue
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(name)
        if not cleaned:
            return []

        existing = {
            t.name.lower(): t
            for t in self.db.scalars(
                select(Tag).where(func.lower(Tag.name).in_([n.lower() for n in cleaned]))
            ).all()
        }
        result: list[Tag] = []
        for name in cleaned:
            tag = existing.get(name.lower())
            if tag is None:
                tag = Tag(name=name, color=DEFAULT_COLOR, use_count=0)
                self.db.add(tag)
                self.db.flush()
                existing[name.lower()] = tag
            result.append(tag)
        return result


def get_tag_service(db: Session) -> TagService:
    return TagService(db)
