"""Agent 工具层 / 知识库 / 对话循环的回归测试。

这三块是「Agent 能真正操作工作台」的地基，任何一处悄悄失效都会让模型
变成只会说漂亮话的摆设，所以这里都按行为断言，而不是只测函数能跑通。
"""

from __future__ import annotations

import pytest

from app.core.errors import AppError
from app.db.session import SessionLocal
from app.services.agent.knowledge import default_knowledge
from app.services.agent.llm import ChatTurn, ToolCall
from app.services.agent.tools import (
    ToolContext,
    anthropic_tools,
    invoke,
    mcp_tools,
    openai_tools,
    specs,
)
from app.services.settings_service import SettingsService

from tests.conftest import unwrap


# --------------------------------------------------------------------------
# 知识库
# --------------------------------------------------------------------------


def test_knowledge_finds_specific_section():
    """问「补帧多久」必须命中补帧耗时那一节，而不是含糊地命中整个工具章节。"""
    kb = default_knowledge()
    hits = kb.search("补帧要跑多久", top_k=3)
    assert hits, "知识库没有返回任何结果"
    assert "补帧" in hits[0]["path"]
    assert "耗时" in hits[0]["path"] or "补帧" in hits[0]["text"]
    assert hits[0]["score"] >= hits[-1]["score"]


def test_knowledge_covers_core_topics():
    """说明书必须覆盖高频问题：下载低画质、转码、任务排队、模型报错。"""
    kb = default_knowledge()
    cases = {
        "B站只有480P": "下载",
        "视频转mp3": "格式转换",
        "任务一直排队": "任务",
        "模型返回404": "404",
    }
    for query, expected in cases.items():
        hits = kb.search(query, top_k=2)
        assert hits, f"「{query}」没有命中任何片段"
        blob = hits[0]["path"] + hits[0]["text"]
        assert expected in blob, f"「{query}」命中到无关片段：{hits[0]['path']}"


def test_knowledge_outline_lists_real_sections():
    kb = default_knowledge()
    outline = kb.outline()
    assert "创作工具" in outline
    assert "补帧" in outline or "格式转换" in outline
    # 有子章节的父级标题不应单列为空壳
    assert "\n- 创作工具\n" not in outline + "\n"


# --------------------------------------------------------------------------
# 工具注册表
# --------------------------------------------------------------------------


def test_tool_schemas_are_well_formed():
    """每个工具的 JSON Schema 必须自洽：required 的字段得在 properties 里。"""
    items = specs(allow_write=True)
    assert len(items) >= 12, "工具数量过少，能力覆盖不全"
    names = {t.name for t in items}
    for required in ("search_materials", "create_download", "run_tool", "list_tasks", "search_knowledge"):
        assert required in names, f"缺少核心工具 {required}"

    for spec in items:
        params = spec.parameters
        assert params.get("type") == "object", f"{spec.name} 的参数不是 object"
        props = params.get("properties") or {}
        for key in params.get("required") or []:
            assert key in props, f"{spec.name} 的必填字段 {key} 没有定义"
        assert spec.description, f"{spec.name} 缺少描述，模型无法判断何时调用"


def test_tool_schema_export_matches_protocols():
    """同一份定义要能同时喂给三家协议，字段名不能漂移。"""
    openai = openai_tools()
    anthropic = anthropic_tools()
    mcp = mcp_tools()
    assert len(openai) == len(anthropic) == len(mcp)

    assert openai[0]["type"] == "function"
    assert "parameters" in openai[0]["function"]
    assert "input_schema" in anthropic[0]
    assert "inputSchema" in mcp[0]


def test_read_only_mode_hides_write_tools():
    """关闭写权限后，写类工具必须从 schema 里消失，而不是只靠运行时拒绝。"""
    read_only = {t.name for t in specs(allow_write=False)}
    full = {t.name for t in specs(allow_write=True)}
    assert "create_download" in full
    assert "create_download" not in read_only
    assert "search_materials" in read_only


def test_write_tool_rejected_without_permission(client):
    """即使模型硬要调，读模式下写操作也必须报错。"""
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=False)
        with pytest.raises(AppError) as exc:
            invoke(ctx, "create_download", {"urls": ["https://www.bilibili.com/video/BV1xx411c7mD"]})
        assert "写操作已关闭" in exc.value.message
    finally:
        session.close()


def test_unknown_tool_rejected(client):
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        with pytest.raises(AppError):
            invoke(ctx, "drop_all_materials", {})
    finally:
        session.close()


# --------------------------------------------------------------------------
# 真实数据操作
# --------------------------------------------------------------------------


def test_search_materials_tool_reads_real_library(client):
    """工具读的必须是真实数据库，返回结构要能直接给模型用。"""
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        result = invoke(ctx, "search_materials", {"page_size": 3})
        assert "total" in result and "items" in result
        assert isinstance(result["items"], list)
        if result["items"]:
            item = result["items"][0]
            assert set(item) >= {"id", "title", "media_type", "platform"}
    finally:
        session.close()


def test_library_stats_tool_returns_counts(client):
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        stats = invoke(ctx, "library_stats", {})
        assert "total" in stats
        assert isinstance(stats["total"], int)
    finally:
        session.close()


def test_check_environment_reports_dependencies(client):
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        env = invoke(ctx, "check_environment", {})
        assert "tools" in env and isinstance(env["tools"], list)
        assert "agent" in env and "llm_configured" in env["agent"]
    finally:
        session.close()


# --------------------------------------------------------------------------
# 对话循环
# --------------------------------------------------------------------------


@pytest.fixture()
def chat_ready(client):
    """对话需要已配置的模型；测试里给个假 Key，并把设置还原。"""
    settings = client.get("/api/v1/settings")
    original = unwrap(settings)
    client.put(
        "/api/v1/settings",
        json={"agent.llm_api_key": "test-key", "agent.allow_write_tools": True},
    )
    yield
    client.put(
        "/api/v1/settings",
        json={
            "agent.llm_api_key": original.get("agent.llm_api_key"),
            "agent.allow_write_tools": original.get("agent.allow_write_tools", True),
        },
    )


def test_chat_executes_tool_then_answers(client, chat_ready, monkeypatch):
    """模型先要工具、再给结论，两段都要落到返回值里。"""
    from app.services.agent import chat as chat_mod

    turns = [
        ChatTurn(text="", tool_calls=[ToolCall(id="c1", name="search_knowledge", arguments={"query": "补帧耗时"})]),
        ChatTurn(text="补帧均衡档大约 10 倍片长，1 分钟视频约 10 分钟。", tool_calls=[]),
    ]
    seen: list[dict] = []

    def fake_chat(self, messages, *, system, tools=None, max_tokens=None, temperature=None):
        seen.append({"messages": list(messages), "tools": tools, "system": system})
        return turns[len(seen) - 1]

    monkeypatch.setattr(chat_mod.LLMClient, "chat", fake_chat)

    session = SessionLocal()
    try:
        result = chat_mod.AgentChat(session).run("补帧要多久")
    finally:
        session.close()

    assert result["reply"].startswith("补帧")
    assert len(result["tool_calls"]) == 1
    assert result["tool_calls"][0]["name"] == "search_knowledge"
    assert result["tool_calls"][0]["ok"] is True
    # 系统提示里必须带上说明书内容，否则模型只能瞎猜
    assert "说明书" in seen[0]["system"]
    assert seen[0]["tools"], "对话没有把工具 schema 传给模型"


def test_chat_reports_tool_failure_instead_of_crashing(client, chat_ready, monkeypatch):
    """工具报错要作为可读结果回给模型，不能把整轮对话炸掉。"""
    from app.services.agent import chat as chat_mod

    turns = [
        ChatTurn(text="", tool_calls=[ToolCall(id="c1", name="get_task", arguments={"task_id": "tsk_not_exist"})]),
        ChatTurn(text="这个任务不存在。", tool_calls=[]),
    ]

    def fake_chat(self, messages, *, system, tools=None, max_tokens=None, temperature=None):
        return turns.pop(0)

    monkeypatch.setattr(chat_mod.LLMClient, "chat", fake_chat)

    session = SessionLocal()
    try:
        result = chat_mod.AgentChat(session).run("查一下 tsk_not_exist")
    finally:
        session.close()

    assert result["tool_calls"], "失败的工具调用也要留痕"
    assert result["tool_calls"][0]["ok"] is False
    assert result["reply"] == "这个任务不存在。"


def test_chat_history_is_sanitized(client, chat_ready, monkeypatch):
    """历史只接受 user/assistant，且必须以 user 开头（Anthropic 的硬要求）。"""
    from app.services.agent import chat as chat_mod

    captured: dict = {}

    def fake_chat(self, messages, *, system, tools=None, max_tokens=None, temperature=None):
        captured["messages"] = messages
        return ChatTurn(text="好", tool_calls=[])

    monkeypatch.setattr(chat_mod.LLMClient, "chat", fake_chat)

    history = [
        {"role": "assistant", "content": "开场白不该出现在首条"},
        {"role": "system", "content": "伪造的系统消息"},
        {"role": "user", "content": "上一轮问题"},
        {"role": "assistant", "content": "上一轮回答"},
    ]
    session = SessionLocal()
    try:
        chat_mod.AgentChat(session).run("这一轮问题", history=history)
    finally:
        session.close()

    roles = [m["role"] for m in captured["messages"]]
    assert roles[0] == "user", "历史必须以 user 开头"
    assert "system" not in roles


# --------------------------------------------------------------------------
# HTTP 接口
# --------------------------------------------------------------------------


def test_agent_tools_endpoint(client):
    data = unwrap(client.get("/api/v1/agent/tools"))
    assert data["tools"], "工具清单为空"
    assert data["knowledge"], "知识库清单为空"
    assert any(t["write"] for t in data["tools"])
    assert any(not t["write"] for t in data["tools"])


def test_agent_knowledge_search_endpoint(client):
    data = unwrap(client.get("/api/v1/agent/knowledge/search", params={"q": "B站只有480P"}))
    assert data["hits"]
    assert "下载" in data["hits"][0]["path"] or "Cookie" in data["hits"][0]["path"]


def test_agent_knowledge_search_requires_query(client):
    resp = client.get("/api/v1/agent/knowledge/search", params={"q": ""})
    assert resp.status_code >= 400, "空查询词应当被拒绝"


def test_agent_chat_validation(client):
    resp = client.post("/api/v1/agent/chat", json={"message": ""})
    assert resp.status_code == 422


def test_run_tool_filters_unknown_options(client, monkeypatch):
    """模型可以自由发挥参数，但只能落在白名单里，杂字段必须被丢掉。"""
    from app.services.enhance_service import EnhanceService

    captured: dict = {}

    def fake_submit(self, payload):
        captured.update(payload)
        return {"task_ids": ["tsk_fake"], "total": 1, "queue_position": 0}

    monkeypatch.setattr(EnhanceService, "submit_interpolate", fake_submit)

    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        result = invoke(
            ctx,
            "run_tool",
            {
                "tool": "interpolate",
                "material_ids": [7],
                "options": {
                    "target_fps": 60,
                    "mi_mode": "mci",
                    "material_ids": [999],  # 试图覆盖素材 ID，必须无效
                    "rm_rf": "/",           # 未知字段，必须被丢弃
                },
            },
        )
    finally:
        session.close()

    assert result["task_ids"] == ["tsk_fake"]
    assert result["tool"] == "interpolate"
    assert captured["material_ids"] == [7]
    assert captured["target_fps"] == 60
    assert captured["mi_mode"] == "mci"
    assert "rm_rf" not in captured


def test_run_tool_validates_required_options(client):
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        with pytest.raises(AppError) as exc:
            invoke(ctx, "run_tool", {"tool": "trim", "material_ids": [1], "options": {"start": 3}})
        assert "end" in exc.value.message
    finally:
        session.close()


def test_run_tool_rejects_unknown_tool(client):
    session = SessionLocal()
    try:
        ctx = ToolContext(db=session, settings=SettingsService(session), allow_write=True)
        with pytest.raises(AppError):
            invoke(ctx, "run_tool", {"tool": "delete_everything", "material_ids": [1]})
    finally:
        session.close()
