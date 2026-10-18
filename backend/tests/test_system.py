"""系统与合规接口测试（docs/API.md 第五章）。"""

from __future__ import annotations

from tests.conftest import unwrap


def test_health(client):
    data = unwrap(client.get("/api/v1/system/health"))
    # ffmpeg 缺失时状态为 degraded（引导用户去设置里配置），否则 ok
    assert data["status"] in {"ok", "degraded"}
    assert data["version"]
    deps = {d["key"]: d for d in data["dependencies"]}
    assert {"yt_dlp", "ffmpeg", "redis"} <= set(deps)
    # ffmpeg 可用性取决于运行环境，只校验结构；不可用时必须给出引导提示
    assert isinstance(deps["ffmpeg"]["available"], bool)
    if not deps["ffmpeg"]["available"]:
        assert deps["ffmpeg"]["hint"]
    assert isinstance(data["mock_mode"], bool)
    assert data["task_broker"] in {"celery", "inline"}


def test_version(client):
    data = unwrap(client.get("/api/v1/system/version"))
    assert data["version"]
    assert data["python"].startswith("3.")


def test_disclaimer_flow(client):
    data = unwrap(client.get("/api/v1/system/disclaimer"))
    assert data["title"]
    assert len(data["content"]) > 50

    accepted = unwrap(
        client.post("/api/v1/system/disclaimer/accept", json={"version": data["version"], "accepted": True})
    )
    assert accepted["accepted"] is True
    assert accepted["accepted_at"]

    again = unwrap(client.get("/api/v1/system/disclaimer"))
    assert again["accepted"] is True


def test_platforms(client):
    data = unwrap(client.get("/api/v1/parse/platforms"))
    codes = {p["code"] for p in data["platforms"]}
    assert codes == {"bilibili", "douyin"}
    media_types = {m["code"] for m in data["media_types"]}
    assert media_types == {"video", "audio", "image"}


def test_openapi_document(client):
    resp = client.get("/api/v1/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    paths = schema["paths"]
    for path in (
        "/api/v1/parse",
        "/api/v1/downloads",
        "/api/v1/materials",
        "/api/v1/tasks",
        "/api/v1/tools/convert",
        "/api/v1/categories",
        "/api/v1/tags",
        "/api/v1/backups",
        "/api/v1/settings",
        "/api/v1/stats/dashboard",
    ):
        assert path in paths, f"OpenAPI 缺少路径 {path}"
