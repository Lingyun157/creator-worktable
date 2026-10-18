"""回归测试：覆盖 2026-10-18 代码审查中已实证修复的缺陷。

每一项都对应审查报告里的一个真实 bug，修复前会失败、修复后通过。
新增用例专门填补原有 82 个用例的覆盖盲区（重试竞态、Cookie、指纹边界、
Range、终态守卫、批量解析凭证等原有测试零覆盖）。
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from sqlalchemy import text

from tests.conftest import unwrap

BILI_URL = "https://www.bilibili.com/video/BV1xx411c7mD"
MB = 1024 * 1024


def _wait_status(task_id: str, statuses: set[str], timeout: float = 20.0) -> dict:
    """轮询任务直到进入指定状态集合。"""
    from app.db.session import SessionLocal
    from app.db.models import Task

    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        db = SessionLocal()
        try:
            task = db.get(Task, task_id)
            last = {"status": task.status, "retry_count": task.retry_count, "progress": task.progress}
            if task.status in statuses:
                return last
        finally:
            db.close()
        time.sleep(0.15)
    raise AssertionError(f"任务 {task_id} 超时未进入 {statuses}：{last}")


def _make_task(task_id: str, **kwargs) -> None:
    from app.db.session import SessionLocal
    from app.db.models import Task

    kwargs.setdefault("type", "download")
    kwargs.setdefault("title", task_id)
    kwargs.setdefault("params", "{}")
    db = SessionLocal()
    try:
        db.add(Task(id=task_id, **kwargs))
        db.commit()
    finally:
        db.close()


# --------------------------------------------------------------------------
# P1-1 自动重试失效
# --------------------------------------------------------------------------


def test_retry_actually_reruns_handler(client):
    """可重试错误必须真正重跑 handler（修复前 submit_task 被 _running 守卫吞掉）。"""
    from app.tasks.jobs import HANDLERS
    from app.tasks.broker import submit_task
    from app.core.constants import ErrorCode, TaskStatus, TaskType
    from app.core.errors import AppError

    calls = {"n": 0}

    def flaky(ctx, params):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise AppError(ErrorCode.DOWNLOAD_FAILED, f"模拟网络故障 {calls['n']}")
        return {"material_ids": [], "output_paths": [], "file_size": 0}

    original = HANDLERS[TaskType.DOWNLOAD]
    HANDLERS[TaskType.DOWNLOAD] = flaky
    try:
        _make_task("t_reg_retry", status=TaskStatus.PENDING, max_retries=2)
        submit_task("t_reg_retry")
        final = _wait_status("t_reg_retry", {TaskStatus.SUCCESS, TaskStatus.FAILED})
    finally:
        HANDLERS[TaskType.DOWNLOAD] = original

    assert calls["n"] == 3, "自动重试应让 handler 总共执行 3 次（1 + 2 次重试）"
    assert final["status"] == TaskStatus.SUCCESS
    assert final["retry_count"] == 2


def test_retry_exhausted_lands_failed(client):
    """重试耗尽后必须落到 failed，不能卡在 queued。"""
    from app.tasks.jobs import HANDLERS
    from app.tasks.broker import submit_task
    from app.core.constants import ErrorCode, TaskStatus, TaskType
    from app.core.errors import AppError

    calls = {"n": 0}

    def always_fail(ctx, params):
        calls["n"] += 1
        raise AppError(ErrorCode.DOWNLOAD_FAILED, "永远失败")

    original = HANDLERS[TaskType.DOWNLOAD]
    HANDLERS[TaskType.DOWNLOAD] = always_fail
    try:
        _make_task("t_reg_exhaust", status=TaskStatus.PENDING, max_retries=2)
        submit_task("t_reg_exhaust")
        final = _wait_status("t_reg_exhaust", {TaskStatus.SUCCESS, TaskStatus.FAILED})
    finally:
        HANDLERS[TaskType.DOWNLOAD] = original

    assert calls["n"] == 3
    assert final["status"] == TaskStatus.FAILED
    assert final["retry_count"] == 2


# --------------------------------------------------------------------------
# P1-2 下载记录状态同步
# --------------------------------------------------------------------------


def test_download_record_synced_on_failure(client):
    """任务失败后 DownloadRecord 必须变 failed（修复前永远停在 pending）。"""
    from app.tasks.jobs import HANDLERS
    from app.tasks.broker import submit_task
    from app.core.constants import ErrorCode, TaskStatus, TaskType
    from app.core.errors import AppError
    from app.db.session import SessionLocal
    from app.db.models import DownloadRecord

    db = SessionLocal()
    try:
        record = DownloadRecord(url="https://example.com/x", platform="bilibili", title="记录同步")
        db.add(record)
        db.commit()
        db.refresh(record)
        record_id = record.id
    finally:
        db.close()

    def fail_once(ctx, params):
        raise AppError(ErrorCode.DOWNLOAD_FAILED, "模拟下载失败")

    original = HANDLERS[TaskType.DOWNLOAD]
    HANDLERS[TaskType.DOWNLOAD] = fail_once
    try:
        _make_task(
            "t_reg_rec", status=TaskStatus.PENDING, max_retries=0, progress=37.0, ref_id=record_id
        )
        submit_task("t_reg_rec")
        _wait_status("t_reg_rec", {TaskStatus.SUCCESS, TaskStatus.FAILED})
    finally:
        HANDLERS[TaskType.DOWNLOAD] = original

    db = SessionLocal()
    try:
        refreshed = db.get(DownloadRecord, record_id)
    finally:
        db.close()
    assert refreshed.status == TaskStatus.FAILED
    assert refreshed.finished_at is not None
    assert refreshed.error_message == "模拟下载失败"


def test_download_record_synced_on_cancel(client):
    """取消排队中的任务，关联下载记录必须变 canceled。"""
    from app.db.session import SessionLocal
    from app.db.models import DownloadRecord
    from app.services.task_service import TaskService
    from app.core.constants import TaskStatus

    db = SessionLocal()
    try:
        record = DownloadRecord(url="https://example.com/y", platform="douyin", title="取消同步")
        db.add(record)
        db.commit()
        db.refresh(record)
        record_id = record.id
    finally:
        db.close()

    _make_task(
        "t_reg_cancel", status=TaskStatus.PENDING, max_retries=0, ref_id=record_id
    )
    db = SessionLocal()
    try:
        service = TaskService(db)
        task = db.get(__import__("app.db.models", fromlist=["Task"]).Task, "t_reg_cancel")
        service.transition(task, TaskStatus.QUEUED)
        db.commit()
        service.cancel(task)
    finally:
        db.close()

    db = SessionLocal()
    try:
        refreshed = db.get(DownloadRecord, record_id)
    finally:
        db.close()
    assert refreshed.status == TaskStatus.CANCELED


# --------------------------------------------------------------------------
# P1-3 yt-dlp Cookie 域名
# --------------------------------------------------------------------------


def test_cookie_domain_derived_from_url():
    from app.services.parsers.ytdlp import _cookie_domain

    assert _cookie_domain("https://www.bilibili.com/video/BV1xx") == ".bilibili.com"
    assert _cookie_domain("http://bilibili.com/x") == ".bilibili.com"
    assert _cookie_domain("https://v.douyin.com/abc/") == ".v.douyin.com"
    assert _cookie_domain("not a url") == ""


def test_cookie_file_writes_real_domain(tmp_path):
    from app.services.parsers.ytdlp import _write_cookie_file

    path = _write_cookie_file("SESSDATA=abc123; bili_jct=xyz", ".bilibili.com")
    assert path is not None
    try:
        content = Path(path).read_text(encoding="utf-8")
    finally:
        Path(path).unlink(missing_ok=True)

    assert ".bilibili.com\tTRUE\t/\tFALSE\t0\tSESSDATA\tabc123" in content
    assert ".domain" not in content, "不得再写死假域名 '.domain'"


def test_cookie_file_returns_none_without_domain():
    from app.services.parsers.ytdlp import _write_cookie_file

    assert _write_cookie_file("a=b", "") is None
    assert _write_cookie_file(";;;", ".bilibili.com") is None


def test_cookie_file_respects_configured_temp_dir(client, tmp_path):
    """storage.temp_dir 设置项必须真正生效（修复前是死设置）。"""
    from app.services.parsers.ytdlp import _write_cookie_file
    from app.services.settings_service import SettingsService
    from app.db.session import SessionLocal

    target = tmp_path / "configured_temp"
    db = SessionLocal()
    try:
        SettingsService(db).update({"storage.temp_dir": str(target)})
        db.commit()  # update() 只 flush，需显式提交才对其它连接可见
    finally:
        db.close()

    path = _write_cookie_file("SESSDATA=abc123", ".bilibili.com")
    assert path is not None
    try:
        assert Path(path).parent == target, f"Cookie 文件应落在配置的临时目录 {target}"
    finally:
        Path(path).unlink(missing_ok=True)

    # 还原默认，避免影响后续用例
    db = SessionLocal()
    try:
        SettingsService(db).reset(["storage.temp_dir"])
    finally:
        db.close()


# --------------------------------------------------------------------------
# P1-4 指纹尾部采样
# --------------------------------------------------------------------------


def test_fingerprint_tail_differs_for_mid_size_files(tmp_path):
    """4~8MB 文件：前 4MB 相同、尾部不同，指纹必须不同（修复前被判为重复）。"""
    from app.services.fingerprint import compute_fingerprint

    head = bytes(range(256)) * (4 * MB // 256)  # 恰好 4MB
    a = tmp_path / "a.bin"
    b = tmp_path / "b.bin"
    c = tmp_path / "c.bin"
    a.write_bytes(head + b"TAIL-ONE" * (MB // 8) + b"\x00" * (2 * MB))
    b.write_bytes(head + b"TAIL-TWO" * (MB // 8) + b"\x00" * (2 * MB))
    c.write_bytes(head + b"TAIL-ONE" * (MB // 8) + b"\x00" * (2 * MB))

    assert compute_fingerprint(a) != compute_fingerprint(b)
    assert compute_fingerprint(a) == compute_fingerprint(c)


def test_fingerprint_small_file_uses_whole_content(tmp_path):
    """小于 4MB 的文件应全量哈希。"""
    from app.services.fingerprint import compute_fingerprint

    a = tmp_path / "small_a.bin"
    b = tmp_path / "small_b.bin"
    a.write_bytes(b"x" * 1000)
    b.write_bytes(b"x" * 999 + b"y")
    assert compute_fingerprint(a) != compute_fingerprint(b)


# --------------------------------------------------------------------------
# P2-B2 Range 后缀范围
# --------------------------------------------------------------------------


def test_stream_range_suffix_returns_tail(client, tmp_path):
    """Range: bytes=-N 必须返回最后 N 字节（RFC 7233）。"""
    from app.db.session import SessionLocal
    from app.db.models import Material

    payload = bytes(range(256)) * 40  # 10240 字节
    path = tmp_path / "range.bin"
    path.write_bytes(payload)

    db = SessionLocal()
    try:
        material = Material(
            title="range-test", file_path=str(path), file_name="range.bin",
            file_size=len(payload), ext="bin", platform="local", media_type="video",
        )
        db.add(material)
        db.commit()
        db.refresh(material)
        material_id = material.id
    finally:
        db.close()

    resp = client.get(f"/api/v1/materials/{material_id}/stream", headers={"Range": "bytes=-500"})
    assert resp.status_code == 206
    assert resp.headers["content-range"] == f"bytes {len(payload) - 500}-{len(payload) - 1}/{len(payload)}"
    assert resp.content == payload[-500:]


def test_stream_range_prefix_still_works(client, tmp_path):
    """前向范围回归：bytes=0-99 仍返回文件头。"""
    from app.db.session import SessionLocal
    from app.db.models import Material

    payload = bytes(range(256)) * 40
    path = tmp_path / "range2.bin"
    path.write_bytes(payload)

    db = SessionLocal()
    try:
        material = Material(
            title="range-test-2", file_path=str(path), file_name="range2.bin",
            file_size=len(payload), ext="bin", platform="local", media_type="video",
        )
        db.add(material)
        db.commit()
        db.refresh(material)
        material_id = material.id
    finally:
        db.close()

    resp = client.get(f"/api/v1/materials/{material_id}/stream", headers={"Range": "bytes=0-99"})
    assert resp.status_code == 206
    assert resp.headers["content-range"] == f"bytes 0-99/{len(payload)}"
    assert resp.content == payload[:100]


def test_stream_range_invalid_returns_416(client, tmp_path):
    from app.db.session import SessionLocal
    from app.db.models import Material

    payload = b"x" * 100
    path = tmp_path / "range3.bin"
    path.write_bytes(payload)

    db = SessionLocal()
    try:
        material = Material(
            title="range-test-3", file_path=str(path), file_name="range3.bin",
            file_size=len(payload), ext="bin", platform="local", media_type="video",
        )
        db.add(material)
        db.commit()
        db.refresh(material)
        material_id = material.id
    finally:
        db.close()

    resp = client.get(f"/api/v1/materials/{material_id}/stream", headers={"Range": "bytes=999-1000"})
    assert resp.status_code == 416


# --------------------------------------------------------------------------
# P2-B3 终态守卫
# --------------------------------------------------------------------------


def test_terminal_guard_not_bypassed_by_stale_cancel_flag(client):
    """SUCCESS + 残留 control_flag='cancel' 不得被重新执行。"""
    from app.tasks import runner
    from app.tasks.jobs import HANDLERS
    from app.db.session import SessionLocal
    from app.db.models import Task
    from app.core.constants import TaskStatus, TaskType

    calls = {"n": 0}

    def spy(ctx, params):
        calls["n"] += 1
        return {"spy": True}

    original = HANDLERS.get(TaskType.BACKUP)
    HANDLERS[TaskType.BACKUP] = spy
    try:
        _make_task(
            "t_reg_guard", status=TaskStatus.SUCCESS, progress=100.0,
            params="{}", result='{"old": true}', max_retries=0,
        )
        db = SessionLocal()
        try:
            task = db.get(Task, "t_reg_guard")
            task.type = TaskType.BACKUP
            task.control_flag = "cancel"
            db.commit()
        finally:
            db.close()

        runner.execute_task("t_reg_guard")
    finally:
        if original is not None:
            HANDLERS[TaskType.BACKUP] = original
        else:
            HANDLERS.pop(TaskType.BACKUP, None)

    assert calls["n"] == 0, "已终态任务不应被重新执行"


def test_succeed_with_stale_cancel_flag_lands_canceled(client):
    """succeed() 时若 control_flag 仍为 cancel，必须落 canceled 而非 success。"""
    from app.db.session import SessionLocal
    from app.db.models import Task
    from app.services.task_service import TaskService
    from app.core.constants import TaskStatus

    _make_task("t_reg_stale", status=TaskStatus.RUNNING, max_retries=0)
    db = SessionLocal()
    try:
        task = db.get(Task, "t_reg_stale")
        task.control_flag = "cancel"
        db.commit()
        TaskService(db).succeed(task, {"ok": True})
    finally:
        db.close()

    db = SessionLocal()
    try:
        refreshed = db.get(Task, "t_reg_stale")
    finally:
        db.close()
    assert refreshed.status == TaskStatus.CANCELED
    assert refreshed.control_flag is None


# --------------------------------------------------------------------------
# WS 快照字段完整性
# --------------------------------------------------------------------------


def test_ws_snapshot_includes_created_at():
    """快照必须带 created_at，否则前端 activeTasks 排序会抛 TypeError。"""
    from app.api.v1.ws import _snapshot

    for item in _snapshot():
        assert item.get("created_at"), f"快照任务缺 created_at：{item}"


def test_dispatch_snapshot_fills_missing_fields():
    """前端快照分发逻辑由 Node 脚本验证（见提交说明），这里验证后端契约：
    快照下发的任务必须带 created_at，前端才能安全排序。"""
    from app.api.v1.ws import _snapshot
    from app.services.task_service import TaskService
    from app.db.session import SessionLocal
    from app.db.models import Task
    from app.core.constants import TaskStatus

    _make_task("t_reg_snap", status=TaskStatus.RUNNING, max_retries=0)
    snapshot = _snapshot()
    assert snapshot, "快照不应为空（刚创建了一个 running 任务）"
    for item in snapshot:
        assert item.get("created_at"), f"快照任务缺 created_at：{item}"
        assert item.get("id") and item.get("status") and item.get("title")


# --------------------------------------------------------------------------
# P3-B2 批量解析凭证
# --------------------------------------------------------------------------


def test_parse_batch_issues_tokens(client):
    """批量解析每条成功结果都必须签发 parse_token（修复前是空拷贝）。"""
    data = unwrap(
        client.post(
            "/api/v1/parse/batch",
            json={"urls": [BILI_URL, "https://www.douyin.com/video/7123456789012345678"]},
        )
    )
    assert data["total"] == 2
    for item in data["items"]:
        if item["success"]:
            assert item["result"].get("parse_token"), "批量解析结果缺少 parse_token"
        else:
            assert item["error"]


# --------------------------------------------------------------------------
# P2-B9 队列位次
# --------------------------------------------------------------------------


def test_queue_position_uses_total_order(client):
    """同一秒创建的任务按 (created_at, id) 全序定位，位次不虚高。"""
    from app.db.session import SessionLocal
    from app.db.models import Task
    from app.services.task_service import TaskService
    from app.core.constants import TaskStatus

    ids = ["t_reg_q1", "t_reg_q2", "t_reg_q3"]
    for task_id in ids:
        _make_task(task_id, status=TaskStatus.QUEUED, max_retries=0)

    db = SessionLocal()
    try:
        service = TaskService(db)
        positions = {}
        for task_id in ids:
            task = db.get(Task, task_id)
            positions[task_id] = service.queue_position(task)
    finally:
        db.close()

    # 三个任务同秒创建：位次必须是 1/2/3 的某个排列，且互不相同
    assert sorted(positions.values()) == [1, 2, 3], f"位次应互不相同且紧凑：{positions}"


# --------------------------------------------------------------------------
# P2-B8 导入判重竞态（同批次）
# --------------------------------------------------------------------------


def test_import_dedupes_within_same_batch(client, tmp_path):
    """同一批次内重复文件必须被跳过（判重查询看不到未提交的新行）。"""
    from app.db.session import SessionLocal
    from app.services.material_service import MaterialService

    src = tmp_path / "src"
    src.mkdir()
    (src / "a.mp4").write_bytes(b"same-bytes-" * 500)
    (src / "b.mp4").write_bytes(b"same-bytes-" * 500)

    db = SessionLocal()
    try:
        service = MaterialService(db)
        first = service.import_one(
            src / "a.mp4", mode="reference", category_id=None, tags=[], skip_duplicate=True, target_dir=tmp_path
        )
        second = service.import_one(
            src / "b.mp4", mode="reference", category_id=None, tags=[], skip_duplicate=True, target_dir=tmp_path
        )
        db.commit()
        # 只统计本次导入产生的素材（会话级 DB 被其他用例共享）
        count = db.execute(
            text("SELECT COUNT(*) FROM materials WHERE file_path LIKE :p"),
            {"p": f"{src}\\%"},
        ).scalar()
    finally:
        db.close()

    assert first is not None
    assert second is None, "同批次重复文件应被跳过"
    assert count == 1


# --------------------------------------------------------------------------
# P2-B4 delete_file
# --------------------------------------------------------------------------


def test_delete_task_with_file_reports_count(client, tmp_path):
    """delete_file=true 必须真实尝试清理文件并返回计数（修复前硬编码 False）。"""
    from app.db.session import SessionLocal
    from app.db.models import Task
    from app.services.task_service import TaskService
    from app.core.constants import TaskStatus
    import json

    victim = tmp_path / "to_delete.bin"
    victim.write_bytes(b"x" * 128)

    _make_task(
        "t_reg_delfile", status=TaskStatus.SUCCESS, progress=100.0, max_retries=0,
        params="{}", result=json.dumps({"output_paths": [str(victim)]}),
    )
    db = SessionLocal()
    try:
        result = TaskService(db).delete("t_reg_delfile", delete_file=True)
        db.commit()
    finally:
        db.close()

    assert result["deleted"] is True
    assert result["files_deleted"] == 1
    assert result["file_deleted"] is True
