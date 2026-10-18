"""首次初始化：内置分类与默认设置。"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DEFAULT_CATEGORIES
from app.db.models import Category, Setting
from app.services.settings_service import SETTING_DEFAULTS, dump_value

logger = logging.getLogger(__name__)


def seed_defaults(db: Session) -> None:
    _seed_categories(db)
    _seed_settings(db)


def _seed_categories(db: Session) -> None:
    existing = {c.slug for c in db.scalars(select(Category)).all() if c.slug}
    created = 0
    for item in DEFAULT_CATEGORIES:
        if item["slug"] in existing:
            continue
        db.add(
            Category(
                name=item["name"],
                slug=item["slug"],
                parent_id=None,
                color=item["color"],
                icon=item["icon"],
                is_system=True,
                is_virtual=item.get("virtual", False),
                sort_order=item["sort_order"],
            )
        )
        created += 1
    if created:
        db.flush()
        logger.info("初始化内置分类 %d 个", created)


def _seed_settings(db: Session) -> None:
    existing = {s.key for s in db.scalars(select(Setting)).all()}
    created = 0
    for key, value in SETTING_DEFAULTS.items():
        if key in existing:
            continue
        db.add(Setting(key=key, value=dump_value(value)))
        created += 1
    if created:
        db.flush()
        logger.info("初始化默认设置 %d 项", created)
