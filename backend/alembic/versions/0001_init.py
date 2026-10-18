"""初始表结构

Revision ID: 0001_init
Revises:
Create Date: 2026-10-03

说明：初始迁移直接依据 ORM 元数据建表，保证与 app/db/models.py 零漂移。
后续变更请使用 `alembic revision --autogenerate -m "..."` 生成增量脚本。

    alembic upgrade head      # 升级到最新
    alembic downgrade base    # 回滚全部
"""

from __future__ import annotations

from alembic import op

from app.db.models import Base

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
