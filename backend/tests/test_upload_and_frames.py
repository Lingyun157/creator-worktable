"""统一拖放上传通道 + 帧工坊服务回归测试。

不依赖真实 ffmpeg：命令构建、项目清单编辑、路径安全、上传入库用纯函数 /
TestClient 覆盖；真实拆帧→编辑→导出在端到端脚本里单独验证。
"""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.services import frame_studio, upload_service


# ---------------------------------------------------------------- 上传通道

def test_upload_then_import_uploads_sync(client: TestClient):
    r = client.post(
        "/api/v1/uploads?name=clip.mp4",
        content=b"fake-video-bytes" * 64,
        headers={"Content-Type": "video/mp4"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0
    info = body["data"]
    assert info["upload_id"]
    assert info["size"] == len(b"fake-video-bytes" * 64)
    assert info["supported"] is True
    # 无 ffprobe 环境下允许探测失败，但上传本身必须成功
    assert "probe" in info and "probe_error" in info

    uid = info["upload_id"]
    r2 = client.post(
        "/api/v1/materials/import-uploads",
        json={"upload_ids": [uid], "wait": True},
    )
    assert r2.status_code in (200, 202)  # 路由声明 202（与目录导入一致）
    data = r2.json()["data"]
    assert data["imported"] == 1
    assert len(data["material_ids"]) == 1
    # 同步导入完成后暂存副本立即回收
    assert not (upload_service.root() / uid).exists()


def test_upload_name_is_sanitized(client: TestClient):
    r = client.post(
        "/api/v1/uploads?name=..%2F..%2Fevil.mp4",
        content=b"abc",
        headers={"Content-Type": "video/mp4"},
    )
    assert r.status_code == 200
    uid = r.json()["data"]["upload_id"]
    assert "/" not in uid and "\\" not in uid and ".." not in uid
    upload_service.delete(uid)


def test_upload_empty_body_rejected(client: TestClient):
    r = client.post("/api/v1/uploads?name=empty.mp4", content=b"")
    assert r.status_code != 200
    assert r.json()["code"] != 0


def test_resolve_rejects_path_traversal():
    with pytest.raises(AppError):
        upload_service.resolve("../../etc/passwd")
    with pytest.raises(AppError):
        upload_service.resolve("not-a-valid-id")
    with pytest.raises(AppError):
        upload_service.resolve(uuid.uuid4().hex[:12] + "_not-exist.mp4")


# ---------------------------------------------------------------- ffmpeg 命令

def test_build_extract_cmd_source_mode():
    opts = {
        "format": "png", "fps_mode": "source", "fps": 24.0,
        "start": 0.0, "end": None, "scale_width": 0, "max_frames": 0,
    }
    cmd = frame_studio.build_extract_cmd("ffmpeg", Path("in.mp4"), opts, Path("f_%06d.png"))
    assert "-fps_mode" in cmd and "passthrough" in cmd
    assert "-c:v" in cmd and "png" in cmd
    assert "-progress" in cmd and "pipe:1" in cmd
    assert all("-ss" != x for x in cmd)  # start=0 时不重复 seek


def test_build_extract_cmd_custom_mode_with_clip_and_limit():
    opts = {
        "format": "jpg", "fps_mode": "custom", "fps": 30.0,
        "start": 1.5, "end": 4.0, "scale_width": 1280, "max_frames": 120,
    }
    cmd = frame_studio.build_extract_cmd("ffmpeg", Path("in.mp4"), opts, Path("f_%06d.jpg"))
    joined = " ".join(cmd)
    assert "-ss 1.500000" in joined
    assert "-t 2.500000" in joined
    assert "fps=30.000000,scale=1280:-2" in joined
    assert "-frames:v" in cmd and "120" in cmd
    assert "mjpeg" in cmd


def test_build_export_cmd_types():
    mp4 = frame_studio.build_export_cmd("ffmpeg", "mp4", "f_%06d.png", 48.0, Path("out.mp4"))
    assert "-framerate 48.000000" in " ".join(mp4)
    assert "libx264" in mp4 and "+faststart" in mp4
    gif = frame_studio.build_export_cmd("ffmpeg", "gif", "f_%06d.png", 12.0, Path("out.gif"))
    assert "palettegen" in " ".join(gif)
    with pytest.raises(RuntimeError):
        frame_studio.build_export_cmd("ffmpeg", "zip", "f_%06d.png", 24.0, Path("out.zip"))


# ---------------------------------------------------------------- 项目清单编辑

def _make_project(frame_count: int = 3) -> tuple[str, Path, dict]:
    pid = uuid.uuid4().hex[:12]
    base = frame_studio.project_dir(pid)
    (base / "frames").mkdir(parents=True, exist_ok=True)
    frames = []
    for i in range(1, frame_count + 1):
        name = f"f_{i:06d}.png"
        (base / "frames" / name).write_bytes(b"frame")
        frames.append({
            "id": uuid.uuid4().hex[:10], "file": name, "thumb": name,
            "has_thumb": False, "type": "original", "size": 5,
        })
    mf = {
        "id": pid, "name": "测试项目", "source": {}, "options": {"fps": 24.0},
        "format": "png", "fps": 24.0, "width": 640, "height": 360,
        "frame_count_original": frame_count, "frames": frames, "exports": [],
    }
    frame_studio.save_manifest(base, mf)
    (base / "original.json").write_text(
        __import__("json").dumps({"frames": frames, "fps": 24.0}), encoding="utf-8"
    )
    return pid, base, mf


def test_project_double_undo_restore_and_delete():
    pid, _, _ = _make_project()
    try:
        assert any(p["id"] == pid for p in frame_studio.list_projects())

        doubled = frame_studio.edit_frames(pid, "double", {})
        assert len(doubled["frames"]) == 6
        assert doubled["fps"] == 48.0
        assert sum(1 for f in doubled["frames"] if f["type"] == "inserted") == 3

        undone = frame_studio.edit_frames(pid, "undo", {})
        assert len(undone["frames"]) == 3
        assert undone["fps"] == 24.0

        frame_studio.edit_frames(pid, "double", {})
        restored = frame_studio.edit_frames(pid, "restore", {})
        assert len(restored["frames"]) == 3

        purged = frame_studio.purge_unused(pid)
        assert purged["removed"] >= 3
    finally:
        assert frame_studio.delete_project(pid) is True
    assert not any(p["id"] == pid for p in frame_studio.list_projects())


def test_project_insert_delete_and_unknown_action():
    pid, _, mf = _make_project()
    try:
        ids = [mf["frames"][0]["id"]]
        inserted = frame_studio.edit_frames(pid, "insert", {"ids": ids})
        assert len(inserted["frames"]) == 4
        assert inserted["frames"][1]["type"] == "inserted"

        deleted = frame_studio.edit_frames(pid, "delete", {"ids": [inserted["frames"][1]["id"]]})
        assert len(deleted["frames"]) == 3

        with pytest.raises(RuntimeError):
            frame_studio.edit_frames(pid, "unknown-action", {})
    finally:
        frame_studio.delete_project(pid)


def test_project_id_validation_and_workspace_traversal():
    with pytest.raises(RuntimeError):
        frame_studio.project_dir("../escape")
    with pytest.raises(RuntimeError):
        frame_studio.resolve_workspace_path("../../secret.txt")
    with pytest.raises(RuntimeError):
        frame_studio.resolve_frame_file("abc", "secrets", "x.png")


def test_referenced_uploads_protects_staging_files():
    pid, base, _ = _make_project(1)
    uid = uuid.uuid4().hex[:12] + "_used.mp4"
    (upload_service.root() / uid).write_bytes(b"source")
    mf_path = base / "manifest.json"
    mf = __import__("json").loads(mf_path.read_text(encoding="utf-8"))
    mf["upload_id"] = uid
    mf_path.write_text(__import__("json").dumps(mf), encoding="utf-8")
    try:
        assert uid in frame_studio.referenced_uploads()
        result = upload_service.cleanup(keep=frame_studio.referenced_uploads())
        assert (upload_service.root() / uid).exists()
        assert result["removed"] >= 0
    finally:
        upload_service.delete(uid)
        frame_studio.delete_project(pid)


# ---------------------------------------------------------------- 路由清单

def test_frames_env_and_tool_card(client: TestClient):
    env = client.get("/api/v1/frames/env")
    assert env.status_code == 200
    data = env.json()["data"]
    assert "projects" in data and "workspace" in data

    tools = client.get("/api/v1/tools").json()["data"]["tools"]
    card = next((t for t in tools if t["key"] == "frame_studio"), None)
    assert card is not None
    assert card["endpoint"] == "/api/v1/frames"
    assert card["group"] == "frame"
