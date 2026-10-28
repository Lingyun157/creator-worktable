"""工作台工具层：把产品能力暴露成模型可调用的函数。

这一层是「Agent 能真正操作工作台」的全部实现。设计上有三条硬约束：

1. **与 API 层同源**。工具调用的是和 HTTP 路由完全相同的 Service 方法，
   不存在「另一套逻辑」，因此行为、校验、副作用都一致。
2. **schema 即文档**。每个工具的 parameters 是标准 JSON Schema，同一份
   定义同时喂给 Anthropic tools、OpenAI tools 和 MCP `tools/list`，
   三端不会漂移。
3. **写操作可关**。设置里 `agent.allow_write_tools` 关闭后，只会暴露
   查询类工具；删除类操作（删素材、删记录）根本不注册，模型无从调用。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.constants import ErrorCode, MediaType, Platform, QualityCode, TaskType
from app.core.errors import AppError
from app.services.download_service import DownloadService
from app.services.enhance_service import EnhanceService
from app.services.material_service import MaterialService
from app.services.parse_service import ParseService
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService
from app.services.tool_service import ToolService

logger = logging.getLogger(__name__)

# 一次工具调用返回给模型的素材条数上限：太多会挤爆上下文
MAX_ITEMS = 50


# --------------------------------------------------------------------------
# 上下文与注册表
# --------------------------------------------------------------------------


@dataclass(slots=True)
class ToolContext:
    db: Session
    settings: SettingsService
    allow_write: bool = True

    def require_write(self, action: str) -> None:
        if not self.allow_write:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                f"写操作已关闭，无法{action}。请在「设置 → AI 创作」打开「允许助手执行操作」",
            )


Handler = Callable[[ToolContext, dict[str, Any]], Any]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    title: str
    description: str
    parameters: dict[str, Any]
    handler: Handler
    write: bool = False
    domain: str = "general"

    def to_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_anthropic(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.parameters,
        }

    def to_mcp(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.parameters,
            "annotations": {
                "readOnlyHint": not self.write,
                "destructiveHint": False,
                "idempotentHint": not self.write,
            },
        }


TOOLS: dict[str, ToolSpec] = {}


def tool(
    name: str,
    *,
    title: str,
    description: str,
    parameters: dict[str, Any],
    write: bool = False,
    domain: str = "general",
) -> Callable[[Handler], Handler]:
    def decorator(fn: Handler) -> Handler:
        TOOLS[name] = ToolSpec(
            name=name,
            title=title,
            description=description,
            parameters=parameters,
            handler=fn,
            write=write,
            domain=domain,
        )
        return fn

    return decorator


def specs(*, allow_write: bool = True) -> list[ToolSpec]:
    items = [t for t in TOOLS.values() if allow_write or not t.write]
    return sorted(items, key=lambda t: (t.domain, t.name))


def openai_tools(*, allow_write: bool = True) -> list[dict[str, Any]]:
    return [t.to_openai() for t in specs(allow_write=allow_write)]


def anthropic_tools(*, allow_write: bool = True) -> list[dict[str, Any]]:
    return [t.to_anthropic() for t in specs(allow_write=allow_write)]


def mcp_tools() -> list[dict[str, Any]]:
    return [t.to_mcp() for t in specs(allow_write=True)]


def invoke(ctx: ToolContext, name: str, args: dict[str, Any]) -> Any:
    spec = TOOLS.get(name)
    if spec is None:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"未知工具：{name}")
    if spec.write:
        ctx.require_write(spec.title)
    cleaned = args if isinstance(args, dict) else {}
    logger.info("Agent 调用工具 %s 参数=%s", name, _short(cleaned))
    return spec.handler(ctx, cleaned)


# --------------------------------------------------------------------------
# 参数辅助
# --------------------------------------------------------------------------


def _short(data: Any, limit: int = 240) -> str:
    text = str(data)
    return text if len(text) <= limit else text[:limit] + "…"


def _s(args: dict[str, Any], key: str, default: str | None = None, *, max_len: int = 2000) -> str | None:
    value = args.get(key)
    if value is None:
        return default
    text = str(value).strip()
    return text[:max_len] if text else default


def _i(
    args: dict[str, Any],
    key: str,
    default: int | None = None,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> int | None:
    value = args.get(key)
    if value is None or value == "":
        return default
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        raise AppError(ErrorCode.VALIDATION_ERROR, f"参数 {key} 需要整数，收到 {value!r}") from None
    if minimum is not None:
        number = max(minimum, number)
    if maximum is not None:
        number = min(maximum, number)
    return number


def _f(args: dict[str, Any], key: str, default: float | None = None) -> float | None:
    value = args.get(key)
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        raise AppError(ErrorCode.VALIDATION_ERROR, f"参数 {key} 需要数字，收到 {value!r}") from None


def _b(args: dict[str, Any], key: str, default: bool) -> bool:
    value = args.get(key)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _ls(args: dict[str, Any], key: str) -> list[str] | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace("，", ",").split(",")]
        return [p for p in parts if p] or None
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()] or None
    return None


def _ids(args: dict[str, Any], key: str = "material_ids") -> list[int]:
    value = args.get(key)
    if value is None:
        value = args.get("material_id")
    if value is None:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少素材 ID")
    if isinstance(value, (int, str)):
        value = [value]
    if not isinstance(value, list):
        raise AppError(ErrorCode.VALIDATION_ERROR, "material_ids 需要整数数组")
    ids: list[int] = []
    for item in value:
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            raise AppError(ErrorCode.VALIDATION_ERROR, f"非法的素材 ID：{item!r}") from None
    if not ids:
        raise AppError(ErrorCode.VALIDATION_ERROR, "material_ids 不能为空")
    return ids


def _material_brief(item: dict[str, Any]) -> dict[str, Any]:
    """精简素材结构：完整 serialize 有 25 个字段，全给模型太浪费上下文。"""
    duration = item.get("duration")
    return {
        "id": item.get("id"),
        "title": item.get("title"),
        "author": item.get("author"),
        "platform": item.get("platform"),
        "media_type": item.get("media_type"),
        "duration": round(float(duration), 1) if isinstance(duration, (int, float)) else None,
        "resolution": f"{item.get('width')}x{item.get('height')}" if item.get("width") else None,
        "size_mb": round((item.get("file_size") or 0) / 1048576, 1),
        "quality": item.get("quality"),
        "tags": [t["name"] for t in item.get("tags") or []],
        "status": item.get("status"),
        "category": item.get("category_name"),
        "path": item.get("file_path"),
    }


def _task_brief(task: Any, *, detail: bool = False) -> dict[str, Any]:
    data = {
        "task_id": task.id,
        "type": task.type,
        "status": task.status,
        "progress": round(float(task.progress or 0), 1),
        "title": task.title,
        "error": task.error_message,
        "created_at": task.created_at.strftime("%Y-%m-%d %H:%M:%S") if task.created_at else None,
    }
    if detail:
        from app.services.task_service import loads

        data["params"] = loads(task.params, {})
        data["result"] = loads(task.result, None)
        data["material_id"] = task.material_id
        data["speed"] = task.speed
        data["eta"] = task.eta
    return data


# --------------------------------------------------------------------------
# 知识库 / 环境
# --------------------------------------------------------------------------


@tool(
    "search_knowledge",
    title="检索工作台使用说明",
    domain="knowledge",
    description=(
        "检索工作台的功能说明与参数手册。当你不确定某个功能怎么用、参数取值范围、"
        "某个报错意味着什么时，先调用它，再回答用户。"
        "问句用自然语言即可，例如「补帧多久」「B站只有480P」「备份怎么改」。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "要查的问题或关键词"},
            "top_k": {"type": "integer", "description": "返回片段数，1~8，默认 4", "minimum": 1, "maximum": 8},
        },
        "required": ["query"],
    },
)
def _search_knowledge(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from app.services.agent.knowledge import default_knowledge

    query = _s(args, "query", "") or ""
    if not query:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 query")
    top_k = _i(args, "top_k", 4, minimum=1, maximum=8) or 4
    kb = default_knowledge(_extra_knowledge_dirs(ctx))
    hits = kb.search(query, top_k=top_k)
    return {
        "query": query,
        "hits": hits,
        "note": "这些是工作台说明书的原文片段，回答时以它为准；没有命中就说明手册未覆盖。",
    }


def _extra_knowledge_dirs(ctx: ToolContext) -> list[Path]:
    raw = ctx.settings.get("agent.knowledge_dirs")
    if not raw:
        return []
    if isinstance(raw, list):
        items = [str(x) for x in raw]
    else:
        text = str(raw).replace("；", ";").replace("\n", ";")
        items = [p for p in text.split(";")]
    return [Path(p.strip()).expanduser() for p in items if p.strip()]


@tool(
    "check_environment",
    title="检查运行环境",
    description=(
        "查看工作台当前的运行状态：ffmpeg / yt-dlp 是否可用、AI 模型是否配置、"
        "渲染环境是否就绪、各工具能否使用。回答「为什么用不了」类问题前先查它。"
    ),
    parameters={"type": "object", "properties": {}},
    domain="knowledge",
)
def _check_environment(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from app.services.agent.settings import AgentSettings

    tools_info = ToolService(ctx.db).list_tools()
    agent_settings = AgentSettings(ctx.settings)
    llm_ok = bool(ctx.settings.get("agent.llm_api_key"))
    image_ok = bool(ctx.settings.get("agent.image_api_key")) or bool(
        ctx.settings.get("agent.image_reuse_llm_key") and llm_ok
    )
    return {
        "tools": [
            {
                "name": item.get("name"),
                "title": item.get("title"),
                "available": item.get("available"),
                "missing": item.get("missing_deps"),
            }
            for item in tools_info.get("tools", [])
        ],
        "ffmpeg": ctx.settings.ffmpeg_path(),
        "yt_dlp": ctx.settings.ytdlp_path(),
        "agent": {
            "llm_configured": llm_ok,
            "llm_provider": ctx.settings.get("agent.llm_provider"),
            "llm_model": ctx.settings.get("agent.llm_model"),
            "image_configured": image_ok,
            "node": agent_settings.node_path(),
            "allow_write_tools": ctx.allow_write,
        },
        "bilibili_cookie": bool(ctx.settings.get("platform.bilibili_cookie")),
        "douyin_cookie": bool(ctx.settings.get("platform.douyin_cookie")),
    }


# --------------------------------------------------------------------------
# 素材库
# --------------------------------------------------------------------------


@tool(
    "library_stats",
    title="素材库统计",
    description="查看素材库总量、分类分布、平台分布、总体积与总时长。用户问「我库里有什么」时先调它。",
    parameters={"type": "object", "properties": {}},
    domain="library",
)
def _library_stats(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return MaterialService(ctx.db).stats()


@tool(
    "search_materials",
    title="检索素材",
    description=(
        "按关键词、平台、类型、标签、时长检索素材库。"
        "只返回精简字段（id/标题/时长/分辨率/路径）。"
        "只要用户提到「找一下」「我那个视频」，先检索拿 id，再做后续操作。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "keyword": {"type": "string", "description": "标题/作者/备注/标签的模糊关键词"},
            "platforms": {
                "type": "array",
                "items": {"type": "string", "enum": ["bilibili", "douyin", "local"]},
                "description": "平台过滤",
            },
            "media_types": {
                "type": "array",
                "items": {"type": "string", "enum": ["video", "audio", "image"]},
                "description": "媒体类型过滤",
            },
            "tags": {"type": "array", "items": {"type": "string"}, "description": "标签名，多个为 AND"},
            "min_duration": {"type": "number", "description": "最短时长（秒）"},
            "max_duration": {"type": "number", "description": "最长时长（秒）"},
            "only_duplicate": {"type": "boolean", "description": "只看重复素材"},
            "sort_by": {
                "type": "string",
                "enum": ["created_at", "duration", "file_size", "title"],
                "description": "排序字段，默认 created_at",
            },
            "order": {"type": "string", "enum": ["asc", "desc"], "description": "默认 desc"},
            "page": {"type": "integer", "minimum": 1, "description": "默认 1"},
            "page_size": {"type": "integer", "minimum": 1, "maximum": 50, "description": "默认 10"},
        },
    },
    domain="library",
)
def _search_materials(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service = MaterialService(ctx.db)
    rows, total, extra = service.list_materials(
        page=_i(args, "page", 1, minimum=1) or 1,
        page_size=_i(args, "page_size", 10, minimum=1, maximum=MAX_ITEMS) or 10,
        keyword=_s(args, "keyword"),
        media_types=_ls(args, "media_types"),
        platforms=_ls(args, "platforms"),
        tag_names=_ls(args, "tags"),
        min_duration=_f(args, "min_duration"),
        max_duration=_f(args, "max_duration"),
        only_duplicate=_b(args, "only_duplicate", False),
        sort_by=_s(args, "sort_by", "created_at") or "created_at",
        order=_s(args, "order", "desc") or "desc",
    )
    items = [_material_brief(x) for x in service.serialize_many(rows)]
    return {"total": total, "page": _i(args, "page", 1), "items": items, "facets": extra}


@tool(
    "get_material",
    title="素材详情",
    description="读取单个素材的完整信息（路径、编码、标签、备注、来源链接）以及文件是否真实存在。",
    parameters={
        "type": "object",
        "properties": {"material_id": {"type": "integer", "description": "素材 ID"}},
        "required": ["material_id"],
    },
    domain="library",
)
def _get_material(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service = MaterialService(ctx.db)
    material_id = _i(args, "material_id")
    if material_id is None:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 material_id")
    material = service.get(material_id)
    data = service.serialize(material)
    data["file_exists"] = bool(data.get("file_path")) and Path(str(data["file_path"])).is_file()
    return data


@tool(
    "import_local_files",
    title="导入本地文件",
    description=(
        "把本机文件或整个目录导入素材库（异步任务）。"
        "路径必须是绝对路径。目录默认递归。导入时会计算指纹，重复文件会被跳过。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "绝对路径列表（文件或目录）",
            },
            "recursive": {"type": "boolean", "description": "目录是否递归，默认 true"},
            "tags": {"type": "array", "items": {"type": "string"}, "description": "导入后打上的标签"},
        },
        "required": ["paths"],
    },
    write=True,
    domain="library",
)
def _import_local_files(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    paths = _ls(args, "paths")
    if not paths:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 paths")
    recursive = _b(args, "recursive", True)
    materials = MaterialService(ctx.db)
    # 先做一次轻量校验，路径不存在时立刻报错，不把错误留到后台
    materials.collect_import_files(paths, recursive=recursive, limit=1)

    params = {
        "paths": paths,
        "recursive": recursive,
        "mode": "copy",
        "tags": _ls(args, "tags") or [],
        "skip_duplicate": True,
        "category_id": materials.default_category_for(Platform.LOCAL, None),
    }
    task = TaskService(ctx.db).create_and_enqueue(
        type_=TaskType.IMPORT,
        title=f"导入本地素材（{len(paths)} 个路径）",
        params=params,
        max_retries=0,
    )
    ctx.db.commit()
    return {"task_id": task.id, "status": task.status, "paths": paths, "note": "导入在后台执行，可用 get_task 查进度"}


# --------------------------------------------------------------------------
# 下载
# --------------------------------------------------------------------------


@tool(
    "parse_link",
    title="解析链接",
    description=(
        "只解析不下载：返回标题、作者、时长、封面、是否合集、分P数量。"
        "用户给出链接但还没说清楚要下载什么时，先用它确认内容，避免下错。"
    ),
    parameters={
        "type": "object",
        "properties": {"url": {"type": "string", "description": "视频链接或包含链接的分享文案"}},
        "required": ["url"],
    },
    domain="download",
)
def _parse_link(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    url = _s(args, "url", "", max_len=2048)
    if not url:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 url")
    result, reason = ParseService(ctx.db).parse(url, expand_collection=True)
    data = result.to_dict()
    data["degraded_reason"] = reason
    data["items"] = data.get("items", [])[:20]
    return data


@tool(
    "create_download",
    title="创建下载任务",
    description=(
        "新建 B站 / 抖音下载任务（异步）。支持一次传多条链接。"
        "画质用 original 走原画质；用户没特别说明时用 original。"
        "下载成功且 auto_add_to_library 为 true 时自动进入素材库。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "urls": {
                "type": "array",
                "items": {"type": "string"},
                "description": "一条或多条链接",
            },
            "quality": {
                "type": "string",
                "enum": ["original", "4k", "1080p", "720p", "480p", "360p", "audio_only"],
                "description": "画质，默认 original",
            },
            "media_type": {
                "type": "string",
                "enum": ["video", "audio", "image"],
                "description": "下载类型，默认 video",
            },
            "tags": {"type": "array", "items": {"type": "string"}, "description": "入库标签"},
            "auto_add_to_library": {"type": "boolean", "description": "完成后自动入库，默认 true"},
            "collection_all": {"type": "boolean", "description": "合集是否全部下载，默认 true"},
        },
        "required": ["urls"],
    },
    write=True,
    domain="download",
)
def _create_download(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    urls = _ls(args, "urls") or ([_s(args, "url")] if _s(args, "url") else [])
    urls = [u for u in urls if u]
    if not urls:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 urls")

    quality = _s(args, "quality", QualityCode.ORIGINAL) or QualityCode.ORIGINAL
    if quality not in {q.value for q in QualityCode}:
        quality = QualityCode.ORIGINAL
    media_type = _s(args, "media_type", MediaType.VIDEO) or MediaType.VIDEO
    if media_type not in {m.value for m in MediaType}:
        media_type = MediaType.VIDEO

    items = []
    for url in urls[:10]:
        items.append(
            {
                "url": url,
                "quality": quality,
                "media_type": media_type,
                "tags": _ls(args, "tags") or [],
                "auto_add_to_library": _b(args, "auto_add_to_library", True),
                "collection": {"all": _b(args, "collection_all", True), "indexes": []},
            }
        )

    result = DownloadService(ctx.db).create_downloads(items)
    return {
        **result,
        "quality": quality,
        "media_type": media_type,
        "note": "已进入下载队列，可用 list_tasks 或 get_task 查看进度",
    }


@tool(
    "list_downloads",
    title="下载记录",
    description="查看历史下载记录，可按状态、平台、关键词、媒体类型过滤。用于排查失败或确认是否下过。",
    parameters={
        "type": "object",
        "properties": {
            "statuses": {
                "type": "array",
                "items": {"type": "string", "enum": ["pending", "queued", "running", "paused", "success", "failed", "canceled"]},
                "description": "状态过滤",
            },
            "platform": {"type": "string", "enum": ["bilibili", "douyin"], "description": "平台过滤"},
            "media_type": {"type": "string", "enum": ["video", "audio", "image"]},
            "keyword": {"type": "string", "description": "标题/作者/链接关键词"},
            "page": {"type": "integer", "minimum": 1},
            "page_size": {"type": "integer", "minimum": 1, "maximum": 50},
        },
    },
    domain="download",
)
def _list_downloads(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service = DownloadService(ctx.db)
    rows, total = service.list_records(
        page=_i(args, "page", 1, minimum=1) or 1,
        page_size=_i(args, "page_size", 10, minimum=1, maximum=MAX_ITEMS) or 10,
        statuses=_ls(args, "statuses"),
        platform=_s(args, "platform"),
        media_type=_s(args, "media_type"),
        keyword=_s(args, "keyword"),
    )
    items = [
        {
            "record_id": r.id,
            "title": r.title,
            "platform": r.platform,
            "media_type": r.media_type,
            "quality": r.quality,
            "status": r.status,
            "file_size_mb": round((r.file_size or 0) / 1048576, 1),
            "error": r.error_message,
            "created_at": r.created_at.strftime("%Y-%m-%d %H:%M") if r.created_at else None,
        }
        for r in rows
    ]
    return {"total": total, "items": items}


# --------------------------------------------------------------------------
# 任务
# --------------------------------------------------------------------------


@tool(
    "list_tasks",
    title="任务列表",
    description="列出任务中心的任务（下载、导入、转码、补帧、成片…），可按状态和类型过滤。",
    parameters={
        "type": "object",
        "properties": {
            "statuses": {
                "type": "array",
                "items": {"type": "string", "enum": ["pending", "queued", "running", "paused", "success", "failed", "canceled"]},
            },
            "types": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [
                        "download", "import", "convert", "trim", "extract_audio", "compress",
                        "subtitle", "crop_cover", "upscale", "interpolate", "backup",
                        "dedup_scan", "agent_video",
                    ],
                },
            },
            "active_only": {"type": "boolean", "description": "只看正在排队/执行的"},
            "keyword": {"type": "string", "description": "标题关键词"},
            "page": {"type": "integer", "minimum": 1},
            "page_size": {"type": "integer", "minimum": 1, "maximum": 50},
        },
    },
    domain="task",
)
def _list_tasks(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    service = TaskService(ctx.db)
    rows, total = service.list(
        page=_i(args, "page", 1, minimum=1) or 1,
        page_size=_i(args, "page_size", 10, minimum=1, maximum=MAX_ITEMS) or 10,
        statuses=_ls(args, "statuses"),
        types=_ls(args, "types"),
        active_only=_b(args, "active_only", False),
        keyword=_s(args, "keyword"),
    )
    return {"total": total, "summary": service.summary(), "items": [_task_brief(r) for r in rows]}


@tool(
    "get_task",
    title="任务详情",
    description="读取单个任务的进度、参数、错误信息与产物（result 里含输出路径和入库素材 ID）。",
    parameters={
        "type": "object",
        "properties": {"task_id": {"type": "string", "description": "任务 ID，如 tsk_xxxx"}},
        "required": ["task_id"],
    },
    domain="task",
)
def _get_task(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    task_id = _s(args, "task_id", "")
    if not task_id:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 task_id")
    return _task_brief(TaskService(ctx.db).get(task_id), detail=True)


@tool(
    "control_task",
    title="控制任务",
    description="暂停、继续、取消或重试任务。取消不可恢复；重试会从头开始。",
    parameters={
        "type": "object",
        "properties": {
            "task_id": {"type": "string"},
            "action": {"type": "string", "enum": ["pause", "resume", "cancel", "retry"]},
        },
        "required": ["task_id", "action"],
    },
    write=True,
    domain="task",
)
def _control_task(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    task_id = _s(args, "task_id", "")
    action = _s(args, "action", "")
    if not task_id or not action:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 task_id 或 action")
    service = TaskService(ctx.db)
    task = service.get(task_id)
    if action == "pause":
        task = service.pause(task)
    elif action == "resume":
        task = service.resume(task)
    elif action == "cancel":
        task = service.cancel(task)
    elif action == "retry":
        task = service.retry(task)
    else:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"不支持的动作：{action}")
    ctx.db.commit()
    return _task_brief(task, detail=True)


# --------------------------------------------------------------------------
# 创作工具
# --------------------------------------------------------------------------

_TOOL_DISPATCH: dict[str, tuple[str, str]] = {
    # tool -> (service, method)
    "convert": ("tool", "submit_convert"),
    "trim": ("tool", "submit_trim"),
    "extract_audio": ("tool", "submit_extract_audio"),
    "compress": ("tool", "submit_compress"),
    "subtitle": ("tool", "submit_subtitle"),
    "crop_cover": ("tool", "submit_crop_cover"),
    "upscale": ("enhance", "submit_upscale"),
    "interpolate": ("enhance", "submit_interpolate"),
}

# 每个工具允许透传的参数，挡住模型乱塞字段
_TOOL_OPTIONS: dict[str, set[str]] = {
    "convert": {"container", "video_codec", "audio_codec", "crf", "preset", "resolution", "audio_bitrate", "output_dir", "add_to_library"},
    "trim": {"start", "end", "mode", "output_format", "reencode", "output_dir", "add_to_library"},
    "extract_audio": {"format", "bitrate", "sample_rate", "channels", "output_dir", "add_to_library"},
    "compress": {"mode", "crf", "target_size_mb", "resolution", "preset", "max_bitrate", "output_dir", "add_to_library"},
    "subtitle": {"language", "model", "format", "translate_to", "output_dir"},
    "crop_cover": {"ratio", "width", "height", "mode", "anchor", "timestamp", "format", "output_dir", "add_to_library", "image_path"},
    "upscale": {"scale", "target_resolution", "model", "sharpen", "crf", "output_dir", "add_to_library", "engine"},
    "interpolate": {"multiplier", "target_fps", "model", "mi_mode", "mc_mode", "me_mode", "vsbmc", "search_param", "crf", "preset", "parallel", "output_dir", "add_to_library", "engine", "mode"},
}


@tool(
    "run_tool",
    title="执行创作工具",
    description=(
        "对素材执行转码 / 截取 / 压缩 / 提取音频 / 提取字幕 / 裁封面 / 超分 / 补帧。异步任务。\n"
        "按 tool 传对应 options：\n"
        "- convert: container(mp4/mkv/mov/mp3/wav/m4a/gif)、crf、resolution\n"
        "- trim: start、end、mode(fast/precise)\n"
        "- extract_audio: format(mp3/wav/m4a)、bitrate\n"
        "- compress: mode(crf/target_size)、crf、target_size_mb\n"
        "- subtitle: model(tiny/base/small/medium)、format(srt/vtt/txt)\n"
        "- crop_cover: ratio(16:9/9:16)、timestamp\n"
        "- upscale: scale(1~4) 或 target_resolution(720p/1080p/2k/4k)\n"
        "- interpolate: target_fps(60/120)、mi_mode(mci/blend/dup)。"
        "用户只说要「变流畅」而没提质量要求时，用 mi_mode=mci + target_fps=60 并说明耗时。\n"
        "不知道素材 ID 时先调 search_materials。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "tool": {
                "type": "string",
                "enum": [
                    "convert", "trim", "extract_audio", "compress",
                    "subtitle", "crop_cover", "upscale", "interpolate",
                ],
            },
            "material_ids": {"type": "array", "items": {"type": "integer"}, "description": "素材 ID 列表"},
            "options": {"type": "object", "description": "该工具的参数对象，见描述"},
        },
        "required": ["tool", "material_ids"],
    },
    write=True,
    domain="tool",
)
def _run_tool(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = _s(args, "tool", "") or ""
    if name not in _TOOL_DISPATCH:
        raise AppError(ErrorCode.VALIDATION_ERROR, f"不支持的工具：{name}")
    ids = _ids(args, "material_ids")
    raw_options = args.get("options") if isinstance(args.get("options"), dict) else {}
    allowed = _TOOL_OPTIONS.get(name, set())
    options = {k: v for k, v in raw_options.items() if k in allowed and v is not None}

    if name == "trim":
        if "end" not in options:
            raise AppError(ErrorCode.VALIDATION_ERROR, "片段截取需要 start 和 end")
        options.setdefault("start", 0)
        payload = {"material_id": ids[0], **options}
    elif name in {"subtitle", "crop_cover"}:
        payload = {"material_id": ids[0], **options}
    else:
        payload = {"material_ids": ids, **options}

    service_name, method = _TOOL_DISPATCH[name]
    service = ToolService(ctx.db) if service_name == "tool" else EnhanceService(ctx.db)
    result = getattr(service, method)(payload)
    return {**result, "tool": name, "note": "任务已提交，用 get_task 轮询进度，完成后 result 里有输出素材 ID"}


@tool(
    "get_tool_output",
    title="工具产出",
    description="读取某个工具任务产出的文件路径与入库素材 ID。",
    parameters={
        "type": "object",
        "properties": {"task_id": {"type": "string"}},
        "required": ["task_id"],
    },
    domain="tool",
)
def _get_tool_output(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    task_id = _s(args, "task_id", "")
    if not task_id:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 task_id")
    return ToolService(ctx.db).task_output(task_id)


# --------------------------------------------------------------------------
# AI 成片
# --------------------------------------------------------------------------


@tool(
    "create_ai_video",
    title="生成 AI 成片",
    description=(
        "提交一条 AI 成片任务：模型写剧本、拆分镜、生成配图、渲染成片（几分钟）。\n"
        "只有用户明确要求「做一条视频 / 出片 / 生成成片」时才调用。"
        "只是聊创作想法时不要调用，先确认需求。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "完整创作需求，2~2000 字"},
            "duration": {"type": "integer", "minimum": 5, "maximum": 300, "description": "成片秒数，默认 30"},
            "aspect": {"type": "string", "enum": ["16:9", "9:16", "1:1", "4:3"], "description": "画幅，默认 16:9"},
            "style": {"type": "string", "description": "风格倾向，可留空"},
            "with_images": {"type": "boolean", "description": "是否生成配图，默认 true"},
        },
        "required": ["prompt"],
    },
    write=True,
    domain="agent",
)
def _create_ai_video(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from app.services.agent.service import AgentService

    prompt = _s(args, "prompt", "", max_len=2000)
    if not prompt:
        raise AppError(ErrorCode.VALIDATION_ERROR, "缺少 prompt")
    payload = {
        "prompt": prompt,
        "duration": _i(args, "duration", 30, minimum=5, maximum=300),
        "aspect": _s(args, "aspect", "16:9"),
        "style": _s(args, "style"),
        "with_images": _b(args, "with_images", True),
        "add_to_library": True,
    }
    return AgentService(ctx.db).submit(payload)


@tool(
    "create_ai_edit",
    title="用素材自动剪辑",
    description=(
        "把素材库里的若干视频剪成一条成片：模型决定每段用哪个素材、切几秒、配什么字幕与转场，"
        "再由 ffmpeg 合成（比「生成 AI 成片」快一个量级，因为不需要画图和逐帧渲染）。\n"
        "调用前必须已有明确的素材 ID。用户只说「帮我剪一下」但没说用哪些素材时，"
        "先用 search_materials 找到候选，把 id 和标题列给用户确认，不要自己猜。"
    ),
    parameters={
        "type": "object",
        "properties": {
            "material_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": "参与剪辑的素材 ID，顺序即建议的上片顺序",
            },
            "copy_text": {
                "type": "string",
                "description": "文案，每行一段；留空则只剪画面、不配字幕",
            },
            "request": {
                "type": "string",
                "description": "剪辑手法要求，如「快节奏卡点、每段 3 秒、叠化转场、开头抓人」",
            },
            "target_duration": {
                "type": "integer",
                "minimum": 3,
                "maximum": 900,
                "description": "成片秒数，留空按素材与文案自动决定",
            },
            "keep_audio": {"type": "boolean", "description": "是否保留素材现场原声，默认 false"},
        },
        "required": ["material_ids"],
    },
    write=True,
    domain="agent",
)
def _create_ai_edit(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    from app.services.agent.service import AgentService

    payload = {
        "material_ids": _ids(args),
        "copy_text": _s(args, "copy_text", "", max_len=8000) or "",
        "request": _s(args, "request", "", max_len=500) or "",
        "target_duration": _i(args, "target_duration", None, minimum=3, maximum=900),
        "keep_audio": _b(args, "keep_audio", False),
        "add_to_library": True,
    }
    return AgentService(ctx.db).submit_edit(payload)
