#!/usr/bin/env python
"""工作台 MCP 服务器（stdio）。

把工作台的 15 个工具和内置说明书暴露给任意 MCP 客户端（Claude Desktop、
Cursor、Windsurf 等），外部 Agent 因此可以直接操作这台机器上的工作台。

为什么自己实现而不是装官方 SDK
------------------------------
MCP 的 stdio 传输就是「一行一个 JSON-RPC 2.0 消息」，服务端只需实现
`initialize` / `tools/list` / `tools/call` / `resources/*` 这几个方法。
自己实现只有 200 行，零第三方依赖，用户 clone 下来不用再装包；
而且工具定义直接复用 `app.services.agent.tools`，与工作台内置助手共用同一份
schema，不会出现「MCP 能调但助手不能调」这种漂移。

用法
----
    python mcp_server.py                  # 直接作为 MCP stdio 服务运行
    python mcp_server.py --print-config    # 打印可直接粘贴的客户端配置
    python mcp_server.py --selftest        # 不走协议，直接列出工具并跑一次检索

客户端配置示例（Claude Desktop 的 claude_desktop_config.json）：

    {
      "mcpServers": {
        "creator-worktable": {
          "command": "python",
          "args": ["D:/创作工作台/backend/mcp_server.py"],
          "env": {"PYTHONIOENCODING": "utf-8"}
        }
      }
    }
"""

from __future__ import annotations

import json
import logging
import sys
import traceback
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 任何非协议输出都会污染 stdout，日志一律走 stderr
logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="[worktable-mcp] %(levelname)s %(message)s")
logger = logging.getLogger("worktable-mcp")

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "creator-worktable", "version": "1.0.0"}
INSTRUCTIONS = (
    "这是本机「创作者多功能工作台」的 MCP 接口。可以检索素材库、创建 B站/抖音下载、"
    "对素材做转码/截取/压缩/提音频/提字幕/裁封面/超分/补帧、查询与调度任务、"
    "提交 AI 成片任务，以及检索工作台使用说明（search_knowledge）。"
    "涉及具体素材时先用 search_materials 拿 ID；耗时任务（补帧、成片）请先告知用户预计时间。"
)


# --------------------------------------------------------------------------
# 协议层
# --------------------------------------------------------------------------


def _write(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _result(msg_id: Any, result: Any) -> None:
    _write({"jsonrpc": "2.0", "id": msg_id, "result": result})


def _error(msg_id: Any, code: int, message: str, data: Any = None) -> None:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    _write({"jsonrpc": "2.0", "id": msg_id, "error": err})


def handle(msg: dict[str, Any]) -> None:
    method = msg.get("method") or ""
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    is_notification = "id" not in msg

    # 通知不需要回复
    if is_notification:
        if method == "notifications/initialized":
            logger.info("客户端握手完成")
        return

    try:
        if method == "initialize":
            _result(
                msg_id,
                {
                    "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"listChanged": False, "subscribe": False},
                    },
                    "serverInfo": SERVER_INFO,
                    "instructions": INSTRUCTIONS,
                },
            )
            return

        if method == "ping":
            _result(msg_id, {})
            return

        if method == "tools/list":
            from app.services.agent.tools import mcp_tools

            _result(msg_id, {"tools": mcp_tools()})
            return

        if method == "tools/call":
            _result(msg_id, _call_tool(str(params.get("name") or ""), params.get("arguments") or {}))
            return

        if method == "resources/list":
            _result(msg_id, {"resources": _resources()})
            return

        if method == "resources/read":
            _result(msg_id, _read_resource(str(params.get("uri") or "")))
            return

        if method == "prompts/list":
            _result(msg_id, {"prompts": []})
            return

        _error(msg_id, -32601, f"不支持的方法：{method}")
    except Exception as exc:  # noqa: BLE001 - 任何异常都要变成协议错误，不能崩进程
        logger.error("处理 %s 失败：%s\n%s", method, exc, traceback.format_exc())
        _error(msg_id, -32603, f"服务器内部错误：{exc}")


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    from app.core.errors import AppError
    from app.db.session import SessionLocal
    from app.services.agent.tools import ToolContext, invoke
    from app.services.settings_service import SettingsService

    if not name:
        return _text_result("缺少工具名", is_error=True)

    db = SessionLocal()
    try:
        settings = SettingsService(db)
        allow_write = _as_bool(settings.get("agent.allow_write_tools"), default=True)
        ctx = ToolContext(db=db, settings=settings, allow_write=allow_write)
        data = invoke(ctx, name, arguments if isinstance(arguments, dict) else {})
        if hasattr(db, "commit"):
            # 工具内部多数自己 commit，这里兜一次，避免部分写入悬空
            try:
                db.commit()
            except Exception:  # noqa: BLE001
                db.rollback()
        text = json.dumps(data, ensure_ascii=False, indent=2, default=str)
        return {
            "content": [{"type": "text", "text": text}],
            "structuredContent": data if isinstance(data, dict) else {"value": data},
            "isError": False,
        }
    except AppError as exc:
        logger.info("工具 %s 业务失败：%s", name, exc.message)
        db.rollback()
        return _text_result(exc.message, is_error=True)
    except Exception as exc:  # noqa: BLE001
        logger.error("工具 %s 异常：%s\n%s", name, exc, traceback.format_exc())
        db.rollback()
        return _text_result(f"工具执行异常：{exc}", is_error=True)
    finally:
        db.close()


def _text_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _as_bool(value: Any, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


# --------------------------------------------------------------------------
# 资源：把说明书以 MCP resource 形式暴露
# --------------------------------------------------------------------------


def _resources() -> list[dict[str, Any]]:
    from app.services.agent.knowledge import default_knowledge

    items = []
    for doc in default_knowledge().docs():
        items.append(
            {
                "uri": f"worktable://knowledge/{doc['doc']}",
                "name": doc["title"],
                "description": f"工作台说明书：{doc['title']}（{doc['chunks']} 段）",
                "mimeType": "text/markdown",
            }
        )
    return items


def _read_resource(uri: str) -> dict[str, Any]:
    from app.core.errors import AppError
    from app.services.agent.knowledge import KNOWLEDGE_DIR

    prefix = "worktable://knowledge/"
    if not uri.startswith(prefix):
        raise AppError(40004, f"未知资源：{uri}")
    name = uri[len(prefix) :]
    if "/" in name or "\\" in name or ".." in name:
        raise AppError(40004, "非法的资源路径")
    path = KNOWLEDGE_DIR / name
    if not path.is_file():
        raise AppError(40004, f"资源不存在：{name}")
    return {
        "contents": [
            {"uri": uri, "mimeType": "text/markdown", "text": path.read_text(encoding="utf-8")}
        ]
    }


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------


def print_config() -> None:
    python = sys.executable.replace("\\", "/")
    script = Path(__file__).resolve().as_posix()
    config = {
        "mcpServers": {
            "creator-worktable": {
                "command": python,
                "args": [script],
                "env": {"PYTHONIOENCODING": "utf-8"},
            }
        }
    }
    print(json.dumps(config, ensure_ascii=False, indent=2))


def selftest() -> int:
    from app.services.agent.knowledge import default_knowledge
    from app.services.agent.tools import mcp_tools

    tools = mcp_tools()
    print(f"工具 {len(tools)} 个：")
    for item in tools:
        flag = "写" if not item["annotations"]["readOnlyHint"] else "读"
        print(f"  [{flag}] {item['name']:<20} {item['title']}")
    kb = default_knowledge()
    docs = kb.docs()
    print(f"\n知识库 {len(docs)} 篇：")
    for doc in docs:
        print(f"  {doc['doc']:<20} {doc['chunks']:>3} 段  {doc['title']}")
    hits = kb.search("补帧多久", top_k=2)
    print("\n检索「补帧多久」：")
    for hit in hits:
        print(f"  {hit['score']:.2f}  {hit['path']}")
    return 0


def main() -> int:
    if "--print-config" in sys.argv:
        print_config()
        return 0
    if "--selftest" in sys.argv:
        return selftest()

    # Windows 默认 GBK，协议必须 UTF-8
    try:
        sys.stdin.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass

    logger.info("工作台 MCP 服务器已启动（stdio）")
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("收到非 JSON 行，已忽略：%s", line[:120])
            continue
        if isinstance(message, dict):
            handle(message)
        elif isinstance(message, list):
            for item in message:
                if isinstance(item, dict):
                    handle(item)
    logger.info("stdin 关闭，服务器退出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
