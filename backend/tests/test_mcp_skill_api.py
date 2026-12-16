"""MCP 服务化与 Skill 渐进式披露测试：FR-04 / FR-05 + E2。"""

from __future__ import annotations

from app.services.agent import tools as agent_tools
from app.services.mcp_service import MCPService
from app.services.skill_service import SkillService
from tests.conftest import unwrap


def test_mcp_info(client):
    data = unwrap(client.get("/api/v1/mcp"))
    assert data["name"] == "creator-workbench"
    assert data["transport"] == "http"


def test_mcp_tools_list_matches_agent_specs(client):
    data = unwrap(client.get("/api/v1/mcp/tools"))
    names = {t["name"] for t in data["tools"]}
    expected = {t.name for t in agent_tools.specs(allow_write=True)}
    assert names == expected
    assert data["count"] == len(expected)
    # 标准 MCP 字段
    first = data["tools"][0]
    assert "inputSchema" in first and "description" in first
    assert "readOnlyHint" in first["annotations"]


def test_mcp_tools_list_can_hide_write(client):
    data = unwrap(client.get("/api/v1/mcp/tools", params={"allow_write": "false"}))
    names = {t["name"] for t in data["tools"]}
    expected = {t.name for t in agent_tools.specs(allow_write=False)}
    assert names == expected


def test_mcp_call_unknown_tool_structured_error(client):
    data = unwrap(client.post("/api/v1/mcp/call", json={"name": "no_such_tool", "arguments": {}}))
    assert data["isError"] is True
    assert data["error"]["code"] == "TOOL_NOT_FOUND"


def test_mcp_call_missing_required_structured_error(client):
    data = unwrap(client.post("/api/v1/mcp/call", json={"name": "library_stats", "arguments": {}}))
    # library_stats 无必填参数，应真实执行成功
    assert data["isError"] is False
    # 找一个有必填参数的工具：create_download
    data2 = unwrap(client.post("/api/v1/mcp/call", json={"name": "parse_link", "arguments": {}}))
    assert data2["isError"] is True
    assert data2["error"]["code"] == "INVALID_ARGUMENTS"
    assert "missing" in data2["error"]


def test_mcp_call_executes_real_tool(client):
    data = unwrap(client.post("/api/v1/mcp/call", json={"name": "library_stats", "arguments": {}}))
    assert data["isError"] is False
    assert data["tool"] == "library_stats"
    assert "structuredContent" in data


def test_skill_metadata_is_lighter_than_body(client):
    meta = unwrap(client.get("/api/v1/skills"))
    assert meta["count"] >= 3
    names = {s["name"] for s in meta["skills"]}
    assert "material-collect" in names
    # 元数据层不含正文
    assert all("body" not in s for s in meta["skills"])

    full = unwrap(client.get("/api/v1/skills/material-collect"))
    assert full["name"] == "material-collect"
    assert "步骤" in full["body"]
    assert full["estimated_tokens"] > 0


def test_skill_auto_select(client):
    data = unwrap(client.post("/api/v1/skills/select", json={"intent": "帮我下载几个游戏视频素材"}))
    assert data["mode"] in {"auto", "auto-fallback"}
    assert data["selected"] == "material-collect"
    assert data["reasons"]


def test_skill_manual_override(client):
    data = unwrap(
        client.post(
            "/api/v1/skills/select",
            json={"intent": "随便做点什么", "manual_skill": "content-compose"},
        )
    )
    assert data["mode"] == "manual"
    assert data["source"] == "user"
    assert data["selected"] == "content-compose"
    assert any("手动" in r for r in data["reasons"])


def test_skill_select_unknown_manual_fails(client):
    resp = client.post(
        "/api/v1/skills/select", json={"intent": "创作", "manual_skill": "not_exist"}
    )
    assert resp.status_code < 500
    assert resp.json()["code"] != 0


def test_skill_service_invalidation(tmp_path):
    """新建 skill 文件后失效缓存，验证注册表可动态扩展。"""
    d = tmp_path / "skills"
    d.mkdir()
    (d / "a.md").write_text(
        "---\nname: alpha\nsummary: test\ndomain: general\nrisk: low\ntriggers: alpha 测试\ntools: run_tool\n---\n\n# 正文\n步骤一",
        encoding="utf-8",
    )
    svc = SkillService(d)
    assert len(svc.list_metadata()) == 1
    (d / "b.md").write_text(
        "---\nname: beta\nsummary: test2\ndomain: general\nrisk: low\ntriggers: beta\ntools: run_tool\n---\n\n# 正文",
        encoding="utf-8",
    )
    assert len(svc.list_metadata()) == 1  # 缓存未失效
    svc.invalidate()
    assert len(svc.list_metadata()) == 2
