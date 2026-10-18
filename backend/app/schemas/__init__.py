"""Pydantic v2 请求 / 响应模型层。

契约来源：docs/API.md（唯一事实来源）。枚举取 `app.core.constants`。
各模块按 API 章节划分：

| 模块 | 对应章节 | 说明 |
|---|---|---|
| `common` | 1.1 / 7.8 / 9.10 | 公共基类与通用出参 |
| `system` | 五 | 健康检查、版本、免责声明 |
| `parse` | 六 | 链接解析与批量解析 |
| `download` | 七 | 下载创建、批量下载、下载记录 |
| `task` | 八 | 任务中心（4.3 Task） |
| `material` | 九 / 十 | 素材库、导入扫描、查重 |
| `category` | 十一 | 分类树 |
| `tag` | 十二 | 标签 |
| `tool` | 十三 | 创作工具集 |
| `backup` | 十四 | 备份 |
| `setting` | 十五 | 设置、存储统计、清理 |
| `stats` | 十六 | 首页统计 |

用法：`from app.schemas import MaterialOut, TaskOut`。
所有出参模型继承 `SchemaBase`（`ConfigDict(from_attributes=True)`），
时间字段一律为 ISO 字符串，不接受 `datetime`。
"""

from __future__ import annotations

from . import (
    backup,
    category,
    common,
    download,
    material,
    parse,
    setting,
    stats,
    system,
    tag,
    task,
    tool,
)
from .backup import *
from .category import *
from .common import *
from .download import *
from .material import *
from .parse import *
from .setting import *
from .stats import *
from .system import *
from .tag import *
from .task import *
from .tool import *

# 显式汇总各子模块的 __all__，避免与 app.db.models 同名对象相互覆盖时难以排查
__all__ = [
    *common.__all__,
    *system.__all__,
    *parse.__all__,
    *task.__all__,
    *download.__all__,
    *material.__all__,
    *category.__all__,
    *tag.__all__,
    *tool.__all__,
    *backup.__all__,
    *setting.__all__,
    *stats.__all__,
]
