"""补齐缺失的外键约束

Revision ID: 0002_fk_constraints
Revises: 0001_init
Create Date: 2026-10-18

背景：代码审查发现 5 个关联字段从未声明外键。`db/session.py` 已启用
`PRAGMA foreign_keys=ON`，但没有约束可执行，导致清理任务/删除素材后
download_records、backups 等表留下指向不存在记录的孤儿数据：

- download_records.task_id      -> tasks.id
- download_records.category_id  -> categories.id
- tasks.material_id             -> materials.id
- tasks.parent_task_id          -> tasks.id（自引用）
- backups.task_id               -> tasks.id

SQLite 不支持 ALTER TABLE ADD CONSTRAINT，必须重建表；这里使用 Alembic
batch 模式（自动完成 反射→建新表→拷贝→删旧表→改名→重建索引）。

注意：本迁移只对「执行过 alembic upgrade」的库生效。运行时 init_db() 走
create_all，新建数据库会自动带上外键，无需迁移。

    alembic upgrade head      # 应用
    alembic downgrade -1      # 回滚（仅撤掉约束定义，数据保留）
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_fk_constraints"
down_revision = "0001_init"
branch_labels = None
depends_on = None


# 升级前先把悬空引用置空：存量孤儿行会让外键变成"定时炸弹"
# （之后任何 UPDATE 这些行都会触发约束失败）。置空不损失任何有效信息。
_CLEANUP = [
    "UPDATE download_records SET task_id = NULL "
    "WHERE task_id IS NOT NULL AND task_id NOT IN (SELECT id FROM tasks)",
    "UPDATE download_records SET category_id = NULL "
    "WHERE category_id IS NOT NULL AND category_id NOT IN (SELECT id FROM categories)",
    "UPDATE backups SET task_id = NULL "
    "WHERE task_id IS NOT NULL AND task_id NOT IN (SELECT id FROM tasks)",
    "UPDATE tasks SET parent_task_id = NULL "
    "WHERE parent_task_id IS NOT NULL AND parent_task_id NOT IN (SELECT id FROM tasks)",
    "UPDATE tasks SET material_id = NULL "
    "WHERE material_id IS NOT NULL AND material_id NOT IN (SELECT id FROM materials)",
]


def upgrade() -> None:
    for stmt in _CLEANUP:
        op.execute(stmt)

    with op.batch_alter_table("download_records", recreate="always") as batch:
        batch.create_foreign_key(
            "fk_download_records_task", "tasks", ["task_id"], ["id"], ondelete="SET NULL"
        )
        batch.create_foreign_key(
            "fk_download_records_category", "categories", ["category_id"], ["id"], ondelete="SET NULL"
        )

    with op.batch_alter_table("backups", recreate="always") as batch:
        batch.create_foreign_key("fk_backups_task", "tasks", ["task_id"], ["id"], ondelete="SET NULL")

    with op.batch_alter_table("tasks", recreate="always") as batch:
        batch.create_foreign_key("fk_tasks_material", "materials", ["material_id"], ["id"], ondelete="SET NULL")
        batch.create_foreign_key("fk_tasks_parent", "tasks", ["parent_task_id"], ["id"], ondelete="SET NULL")


def downgrade() -> None:
    with op.batch_alter_table("tasks", recreate="always") as batch:
        batch.drop_constraint("fk_tasks_parent", type_="foreignkey")
        batch.drop_constraint("fk_tasks_material", type_="foreignkey")

    with op.batch_alter_table("backups", recreate="always") as batch:
        batch.drop_constraint("fk_backups_task", type_="foreignkey")

    with op.batch_alter_table("download_records", recreate="always") as batch:
        batch.drop_constraint("fk_download_records_category", type_="foreignkey")
        batch.drop_constraint("fk_download_records_task", type_="foreignkey")
