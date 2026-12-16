"""API v1 路由聚合。

每个业务模块一个 router，统一挂载到 `/api/v1` 前缀，路由表顺序与 docs/API.md 对齐。
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    agent,
    backups,
    categories,
    classification,
    dataset,
    douyin,
    instruction_dataset,
    downloads,
    lora,
    frames,
    materials,
    mcp_skill,
    music,
    parse,
    settings,
    skin,
    stats,
    system,
    tags,
    tasks,
    tools,
    uploads,
    workflow_publish,
    ws,
)

api_router = APIRouter()

# 系统与合规
api_router.include_router(system.router)
# 链接解析
api_router.include_router(parse.router)
# 下载
api_router.include_router(downloads.router)
# 任务中心
api_router.include_router(tasks.router)
# 素材库与查重
api_router.include_router(materials.router)
# 数据集管理与评测支撑（FR-03 / FR-13）
api_router.include_router(dataset.router)
# 视频智能标注与分类（FR-02）
api_router.include_router(classification.router)
# 指令数据集（LoRA 微调数据源）
api_router.include_router(instruction_dataset.router)
# QLoRA 训练编排（环境探测 / 训练 / 评测）
api_router.include_router(lora.router)
# 分类 / 标签
api_router.include_router(categories.router)
api_router.include_router(tags.router)
# 创作工具（含帧工坊）
api_router.include_router(tools.router)
api_router.include_router(frames.router)
# 抖音开放 CLI（只读查询与扫码授权）
api_router.include_router(douyin.router)
# 统一拖放上传暂存区
api_router.include_router(uploads.router)
# MCP Server 与 Skill 注册表（FR-04 / FR-05）
api_router.include_router(mcp_skill.router)
# AI 智能成片
api_router.include_router(agent.router)
# 备份
api_router.include_router(backups.router)
# 设置 / 统计
api_router.include_router(settings.router)
api_router.include_router(stats.router)
# 背景音乐歌单
api_router.include_router(music.router)
# 自定义皮肤素材（上传 / 扫盘 / 删除）
api_router.include_router(skin.router)
# 工作流引擎与发布门禁（FR-09 / FR-10 / FR-11）
api_router.include_router(workflow_publish.router)
# WebSocket
api_router.include_router(ws.router)

__all__ = ["api_router"]
