"""分类服务：三级分类树、素材计数、增删改与拖拽排序。

对应 docs/API.md 第十一章「分类 Categories」，以及 4.5 Category 数据模型。
计数规则：统计素材时排除 ``status != 'ready'``（文件丢失/损坏的不计入）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import category_not_found, conflict, validation_error
from app.db.models import Category, Material

# 分类树最大层级（根节点为第 1 级）
MAX_DEPTH = 3
# 删除分类时素材的默认归属分类
PERSONAL_SLUG = "personal"
DEFAULT_COLOR = "#4C8DFF"
DEFAULT_ICON = "folder"
MAX_NAME_LENGTH = 100


def payload_dict(payload: Any) -> dict[str, Any]:
    """把 pydantic 入参对象或 dict 统一转成 dict（容忍两者）。"""
    if payload is None:
        return {}
    if isinstance(payload, dict):
        return dict(payload)
    dump = getattr(payload, "model_dump", None)
    if callable(dump):
        try:
            return dict(dump(exclude_unset=False))
        except TypeError:  # pragma: no cover - 兼容旧签名
            return dict(dump())
    return dict(getattr(payload, "__dict__", {}) or {})


class CategoryService:
    """分类读写。所有方法抛出 AppError，由异常处理器统一转换。"""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _all(self) -> list[Category]:
        """全部分类，按 sort_order、id 升序（API.md 11.1 排序规则）。"""
        stmt = select(Category).order_by(Category.sort_order.asc(), Category.id.asc())
        return list(self.db.scalars(stmt).all())

    def _children_map(self, cats: list[Category]) -> dict[int | None, list[Category]]:
        mapping: dict[int | None, list[Category]] = {}
        for cat in cats:
            mapping.setdefault(cat.parent_id, []).append(cat)
        return mapping

    def _depth_of(self, cat: Category, by_id: dict[int, Category]) -> int:
        """节点层级，根节点为 1。"""
        depth = 1
        seen: set[int] = set()
        cur = cat
        while cur.parent_id is not None and cur.parent_id not in seen:
            seen.add(cur.id)
            parent = by_id.get(cur.parent_id)
            if parent is None:
                break
            depth += 1
            cur = parent
        return depth

    def _subtree_ids(self, cid: int, cats: list[Category]) -> list[int]:
        """返回以 cid 为根的整棵子树 id（含自身），按层级从深到浅排列。"""
        children = self._children_map(cats)
        ordered: list[int] = []

        def walk(node_id: int) -> None:
            for child in children.get(node_id, []):
                if child.id == node_id:  # 防御自环
                    continue
                walk(child.id)
            ordered.append(node_id)

        walk(cid)
        return ordered

    def _direct_counts(self) -> dict[int, int]:
        """直属素材数（仅 status='ready'），一条 SQL 聚合完成。"""
        stmt = (
            select(Material.category_id, func.count(Material.id))
            .where(Material.category_id.is_not(None), Material.status == "ready")
            .group_by(Material.category_id)
        )
        return {int(cid): int(n) for cid, n in self.db.execute(stmt).all() if cid is not None}

    def _count_maps(self) -> tuple[dict[int, int], dict[int, int]]:
        """返回 (直属计数, 含子孙计数)。"""
        direct = self._direct_counts()
        cats = self._all()
        children = self._children_map(cats)
        totals: dict[int, int] = {}

        def walk(cat: Category) -> int:
            if cat.id in totals:
                return totals[cat.id]
            total = direct.get(cat.id, 0)
            for child in children.get(cat.id, []):
                if child.id == cat.id:
                    continue
                total += walk(child)
            totals[cat.id] = total
            return total

        for cat in cats:
            walk(cat)
        return direct, totals

    @staticmethod
    def to_dict(cat: Category, direct: dict[int, int], totals: dict[int, int], children: list[dict] | None = None) -> dict[str, Any]:
        """分类出参（API.md 4.5）。"""
        return {
            "id": cat.id,
            "name": cat.name,
            "slug": cat.slug,
            "parent_id": cat.parent_id,
            "color": cat.color,
            "icon": cat.icon,
            "is_system": bool(cat.is_system),
            "is_virtual": bool(cat.is_virtual),
            "sort_order": cat.sort_order,
            "material_count": int(direct.get(cat.id, 0)),
            "total_count": int(totals.get(cat.id, 0)),
            "children": list(children or []),
        }

    def _snapshot(self) -> tuple[list[Category], dict[int, Category], dict[int, int], dict[int, int]]:
        cats = self._all()
        by_id = {c.id: c for c in cats}
        direct, totals = self._count_maps()
        return cats, by_id, direct, totals

    def _ensure_unique_name(self, name: str, parent_id: int | None, exclude_id: int | None) -> None:
        """同名同父唯一（API.md 11.2，冲突抛 10003）。"""
        stmt = select(Category.id).where(
            Category.name == name,
            Category.parent_id.is_(None) if parent_id is None else Category.parent_id == parent_id,
        )
        if exclude_id is not None:
            stmt = stmt.where(Category.id != exclude_id)
        if self.db.scalar(stmt) is not None:
            raise conflict(f"同级分类下已存在同名分类「{name}」")

    def _ensure_unique_slug(self, slug: str | None, exclude_id: int | None) -> None:
        if not slug:
            return
        stmt = select(Category.id).where(Category.slug == slug)
        if exclude_id is not None:
            stmt = stmt.where(Category.id != exclude_id)
        if self.db.scalar(stmt) is not None:
            raise conflict(f"分类标识「{slug}」已存在")

    def _check_depth(self, parent: Category, by_id: dict[int, Category]) -> None:
        if self._depth_of(parent, by_id) + 1 > MAX_DEPTH:
            raise validation_error(f"分类层级最深 {MAX_DEPTH} 级，无法在该分类下继续新建子分类")

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def flat(self, with_count: bool = True) -> list[dict[str, Any]]:
        """扁平分类列表（API.md 11.1，tree=false）。"""
        cats = self._all()
        if with_count:
            direct, totals = self._count_maps()
        else:
            direct, totals = {}, {}
        return [self.to_dict(c, direct, totals) for c in cats]

    def tree(self, with_count: bool = True) -> dict[str, Any]:
        """分类树（API.md 11.1）。返回 {"items": [...], "total": 顶层节点数}。"""
        cats = self._all()
        if with_count:
            direct, totals = self._count_maps()
        else:
            direct, totals = {}, {}

        children = self._children_map(cats)
        built: dict[int, dict[str, Any]] = {}
        visiting: set[int] = set()

        def build(cat: Category) -> dict[str, Any]:
            if cat.id in built:
                return built[cat.id]
            if cat.id in visiting:  # 防御脏数据造成的环
                return self.to_dict(cat, direct, totals)
            visiting.add(cat.id)
            kids = [build(c) for c in children.get(cat.id, []) if c.id != cat.id]
            visiting.discard(cat.id)
            node = self.to_dict(cat, direct, totals, kids)
            built[cat.id] = node
            return node

        roots = [build(c) for c in children.get(None, [])]
        # 兜底：父节点已丢失的孤立节点也归入顶层，避免数据丢失
        seen = {r["id"] for r in roots}
        for cat in cats:
            if cat.id not in seen and cat.parent_id is not None and cat.parent_id not in built:
                roots.append(built[cat.id])
                seen.add(cat.id)
        return {"items": roots, "total": len(roots)}

    def get(self, cid: int) -> Category:
        """按 id 取 ORM 对象，不存在抛 40003。"""
        cat = self.db.get(Category, cid)
        if cat is None:
            raise category_not_found(f"分类不存在：{cid}")
        return cat

    # 供其他 service 复用的公开入口
    def all_categories(self) -> list[Category]:
        """全部分类 ORM 列表（按 sort_order 排序）。"""
        return self._all()

    def subtree_ids(self, cid: int) -> list[int]:
        """以 cid 为根的子树 id（含自身），深度从深到浅。"""
        return self._subtree_ids(cid, self._all())

    def get_detail(self, cid: int) -> dict[str, Any]:
        """单个分类详情（API.md 11.3）。"""
        cat = self.get(cid)
        direct, totals = self._count_maps()
        cats = self._all()
        children = self._children_map(cats)
        kids = [
            self.to_dict(c, direct, totals)
            for c in children.get(cid, [])
            if c.id != cid
        ]
        return self.to_dict(cat, direct, totals, kids)

    # ------------------------------------------------------------------
    # 写操作
    # ------------------------------------------------------------------

    def create(self, payload: Any) -> dict[str, Any]:
        """新建分类（API.md 11.2）。"""
        data = payload_dict(payload)
        name = str(data.get("name") or "").strip()
        if not name:
            raise validation_error("分类名称不能为空")
        if len(name) > MAX_NAME_LENGTH:
            raise validation_error(f"分类名称最长 {MAX_NAME_LENGTH} 个字符")

        cats = self._all()
        by_id = {c.id: c for c in cats}
        parent_id = data.get("parent_id")
        if parent_id is not None:
            parent_id = int(parent_id)
            parent = by_id.get(parent_id)
            if parent is None:
                raise category_not_found(f"父分类不存在：{parent_id}")
            self._check_depth(parent, by_id)

        self._ensure_unique_name(name, parent_id, None)
        slug = data.get("slug") or None
        if slug:
            slug = str(slug).strip() or None
        self._ensure_unique_slug(slug, None)

        cat = Category(
            name=name,
            slug=slug,
            parent_id=parent_id,
            color=str(data.get("color") or DEFAULT_COLOR),
            icon=str(data.get("icon") or DEFAULT_ICON),
            is_system=False,
            is_virtual=False,
            sort_order=int(data.get("sort_order") or 0),
        )
        self.db.add(cat)
        self.db.flush()
        direct, totals = self._count_maps()
        result = self.to_dict(cat, direct, totals)
        self.db.commit()
        return result

    def update(self, cid: int, payload: Any) -> dict[str, Any]:
        """更新分类（API.md 11.4，全量覆盖，不允许改 slug / is_system）。"""
        cat = self.get(cid)
        data = payload_dict(payload)
        cats = self._all()
        by_id = {c.id: c for c in cats}

        name = data.get("name")
        if name is not None:
            name = str(name).strip()
            if not name:
                raise validation_error("分类名称不能为空")
            if len(name) > MAX_NAME_LENGTH:
                raise validation_error(f"分类名称最长 {MAX_NAME_LENGTH} 个字符")
            if cat.is_virtual and name != cat.name:
                raise conflict(f"虚拟分类「{cat.name}」不可重命名")

        if "parent_id" in data:
            new_parent_id = data.get("parent_id")
            new_parent_id = int(new_parent_id) if new_parent_id is not None else None
            if new_parent_id is not None:
                if new_parent_id == cid:
                    raise validation_error("父分类不能指向自身")
                if new_parent_id in set(self._subtree_ids(cid, cats)) - {cid}:
                    raise validation_error("父分类不能指向自身的子孙分类")
                parent = by_id.get(new_parent_id)
                if parent is None:
                    raise category_not_found(f"父分类不存在：{new_parent_id}")
                # 层级校验：子树最大深度 + 新父层级
                subtree = self._subtree_ids(cid, cats)
                subtree_depth = max(self._depth_of(by_id[sid], by_id) for sid in subtree if sid in by_id)
                own_depth = self._depth_of(cat, by_id)
                parent_depth = self._depth_of(parent, by_id)
                if parent_depth + (subtree_depth - own_depth + 1) > MAX_DEPTH:
                    raise validation_error(f"分类层级最深 {MAX_DEPTH} 级")
                if cat.is_virtual:
                    raise conflict(f"虚拟分类「{cat.name}」不可移动")
            cat.parent_id = new_parent_id

        if name is not None and name != cat.name:
            self._ensure_unique_name(name, cat.parent_id, exclude_id=cid)
            cat.name = name

        if data.get("color"):
            cat.color = str(data["color"])
        if data.get("icon"):
            cat.icon = str(data["icon"])
        if data.get("sort_order") is not None:
            cat.sort_order = int(data["sort_order"])

        self.db.flush()
        direct, totals = self._count_maps()
        children = self._children_map(self._all())
        kids = [self.to_dict(c, direct, totals) for c in children.get(cid, []) if c.id != cid]
        result = self.to_dict(cat, direct, totals, kids)
        self.db.commit()
        return result

    def _personal_category(self) -> Category:
        """删除分类时素材的默认归属；内置分类缺失时自动补建。"""
        cat = self.db.scalar(select(Category).where(Category.slug == PERSONAL_SLUG))
        if cat is not None:
            return cat
        cat = Category(
            name="自用素材",
            slug=PERSONAL_SLUG,
            parent_id=None,
            color="#4CAF50",
            icon="folder",
            is_system=True,
            is_virtual=False,
            sort_order=60,
        )
        self.db.add(cat)
        self.db.flush()
        return cat

    def delete(self, cid: int, move_to: int | None = None) -> dict[str, Any]:
        """删除分类（API.md 11.5）。素材自动迁移，返回 moved_count / deleted_children。"""
        cat = self.get(cid)
        if cat.is_virtual:
            raise conflict(f"虚拟分类「{cat.name}」不可删除")

        cats = self._all()
        subtree = self._subtree_ids(cid, cats)  # 含自身，深度从深到浅
        descendant_ids = [i for i in subtree if i != cid]

        has_material = self.db.scalar(
            select(func.count(Material.id)).where(Material.category_id.in_(subtree))
        ) or 0

        if move_to is not None:
            move_to = int(move_to)
            if move_to in subtree:
                raise validation_error("目标分类不能是自身或其子孙分类")
            target = self.get(move_to)
        else:
            target = self._personal_category()

        moved = 0
        if has_material:
            result = self.db.execute(
                update(Material)
                .where(Material.category_id.in_(subtree))
                .values(category_id=target.id, updated_at=datetime.now())
            )
            moved = int(result.rowcount or 0)

        self.db.flush()
        self.db.execute(delete(Category).where(Category.id.in_(subtree)))
        self.db.commit()
        return {"deleted": True, "moved_count": moved, "deleted_children": len(descendant_ids)}

    def reorder(self, items: Any) -> dict[str, Any]:
        """拖拽排序（API.md 11.6）。items: [{id, parent_id, sort_order}]。"""
        if isinstance(items, list):
            raw = items
        elif isinstance(items, dict):
            raw = items.get("items")
        else:
            raw = getattr(items, "items", None)
        entries = [payload_dict(x) for x in (raw or [])]
        if not entries:
            raise validation_error("items 不能为空")

        cats = self._all()
        by_id = {c.id: c for c in cats}
        pending: list[tuple[Category, int | None, int | None]] = []
        for entry in entries:
            cid = entry.get("id")
            if cid is None:
                raise validation_error("每一项都必须包含 id")
            cid = int(cid)
            cat = by_id.get(cid)
            if cat is None:
                raise category_not_found(f"分类不存在：{cid}")
            if cat.is_virtual and entry.get("parent_id") is not None:
                raise conflict(f"虚拟分类「{cat.name}」不可移动")

            new_parent_id = entry.get("parent_id", cat.parent_id)
            new_parent_id = int(new_parent_id) if new_parent_id is not None else None
            if new_parent_id is not None:
                if new_parent_id == cid:
                    raise validation_error("父分类不能指向自身")
                if new_parent_id in set(self._subtree_ids(cid, cats)) - {cid}:
                    raise validation_error("父分类不能指向自身的子孙分类")
                parent = by_id.get(new_parent_id)
                if parent is None:
                    raise category_not_found(f"父分类不存在：{new_parent_id}")
                own_depth = self._depth_of(cat, by_id)
                subtree_depth = max(
                    self._depth_of(by_id[s], by_id) for s in self._subtree_ids(cid, cats) if s in by_id
                )
                if self._depth_of(parent, by_id) + (subtree_depth - own_depth + 1) > MAX_DEPTH:
                    raise validation_error(f"分类层级最深 {MAX_DEPTH} 级")

            sort_order = entry.get("sort_order")
            pending.append((cat, new_parent_id, int(sort_order) if sort_order is not None else None))

        for cat, new_parent_id, sort_order in pending:
            cat.parent_id = new_parent_id
            if sort_order is not None:
                cat.sort_order = sort_order
        self.db.commit()
        return {"updated": len(pending)}


def get_category_service(db: Session) -> CategoryService:
    return CategoryService(db)
