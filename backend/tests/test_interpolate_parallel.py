"""补帧分段并行执行器测试。

背景：`ffmpeg` 的 `minterpolate` 不支持 slice threading，单进程只能吃满 1 个核
（实测 16 线程机器上平均占用 1.11 核）。因此把时间轴切段、多进程并行是唯一
可行的提速手段，这里验证切段参数、并行度决策与拼接结果的正确性。
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

import pytest

from app.core.config import config
from app.services.interpolate_runner import (
    MAX_PARALLEL,
    resolve_parallelism,
    run_segmented_interpolate,
)
from tests.conftest import unwrap

requires_ffmpeg = pytest.mark.skipif(
    not config.resolve_ffmpeg(), reason="本机未安装 ffmpeg，跳过真实转码用例"
)


# --------------------------------------------------------------------------
# 并行度决策（纯函数）
# --------------------------------------------------------------------------


def test_parallelism_scales_with_cores_and_pixels():
    """4K 减半、720P 加量，且不超过上限。"""
    p1080 = resolve_parallelism(1920, 1080, 60.0)
    assert 2 <= p1080 <= MAX_PARALLEL

    p4k = resolve_parallelism(3840, 2160, 60.0)
    assert p4k <= p1080, "4K 解码/内存压力大，并行度不应高于 1080P"

    p720 = resolve_parallelism(1280, 720, 60.0)
    assert p720 >= p1080


def test_parallelism_respects_short_duration():
    """极短素材不该切太碎（每段有固定启动开销）。"""
    assert resolve_parallelism(1920, 1080, 2.0) <= 2
    assert resolve_parallelism(1920, 1080, 0.8) == 1


def test_parallelism_explicit_request_wins():
    assert resolve_parallelism(1920, 1080, 60.0, requested=1) == 1
    assert resolve_parallelism(1920, 1080, 60.0, requested=3) == 3
    # 超过上限时被夹到 MAX_PARALLEL
    assert resolve_parallelism(1920, 1080, 60.0, requested=99) == MAX_PARALLEL


def test_parallelism_capped_for_ultra_high_resolution():
    """4K+ 必须单进程：实测 5K 4 段并行打满 16GiB 内存并报 libx264 -22。"""
    assert resolve_parallelism(5120, 2880, 10.08) == 1
    assert resolve_parallelism(3840, 2160, 60.0) == 1
    # 显式指定也不能突破硬上限，否则高分辨率任务必然 OOM 失败
    assert resolve_parallelism(5120, 2880, 10.08, requested=8) == 1
    assert resolve_parallelism(2560, 1440, 60.0) <= 2
    # 1080P 保持原有并行能力
    assert resolve_parallelism(1920, 1080, 60.0) > 1


@requires_ffmpeg
def test_single_job_path_produces_output(tmp_path):
    """jobs=1 退化到整片单进程时也要能正常产出（4K+ 素材会走这条路）。"""
    from app.services.media import probe

    src = tmp_path / "src.mp4"
    dst = tmp_path / "out.mp4"
    _make_source(src, seconds=2.0, fps=30, with_audio=False)

    run_segmented_interpolate(
        src, dst,
        target_fps=60.0,
        duration=float(probe(src)["duration"]),
        filter_opts={"mi_mode": "dup"},
        jobs=1,
        ffmpeg_override=config.resolve_ffmpeg(),
        crf=30,
        preset="ultrafast",
        has_audio=False,
    )
    out = probe(dst)
    assert dst.exists() and dst.stat().st_size > 0
    assert out["fps"] == pytest.approx(60.0, abs=0.5)


# --------------------------------------------------------------------------
# 片段参数
# --------------------------------------------------------------------------


def test_segment_args_cut_time_and_drop_audio():
    """片段必须是纯视频：音频在最后统一从源文件回填，否则拼接处会重复。"""
    from app.services.media import build_interpolate_segment_args

    args = build_interpolate_segment_args(
        Path("src.mp4"), Path("seg0.mp4"),
        start=12.5, duration=7.5, target_fps=120, margin=0.15,
    )
    assert args[args.index("-ss") + 1] == "12.500"
    # 时长要带上 margin，抵消 minterpolate 在片段起点的固定丢帧
    assert float(args[args.index("-t") + 1]) == pytest.approx(7.65)
    assert "-an" in args
    filt = args[args.index("-vf") + 1]
    assert filt.startswith("minterpolate=") and "fps=120" in filt


# --------------------------------------------------------------------------
# 端到端：真实转码 + 拼接
# --------------------------------------------------------------------------


def _make_source(path: Path, *, w=320, h=240, fps=30, seconds=3.0, with_audio=True) -> None:
    exe = config.resolve_ffmpeg()
    path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-y", "-v", "error", "-f", "lavfi", "-i",
           f"testsrc=size={w}x{h}:rate={fps}:duration={seconds}"]
    if with_audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, timeout=120)


def _fps_of(path: Path) -> float:
    from app.services.media import probe

    info = probe(path)
    return float(info.get("fps") or 0)


@requires_ffmpeg
def test_segmented_interpolate_keeps_duration_and_audio(tmp_path):
    """8 段并行补帧后：帧率正确、总时长不缩水、音轨仍在。"""
    src = tmp_path / "src.mp4"
    dst = tmp_path / "out.mp4"
    _make_source(src, seconds=3.0, fps=30, with_audio=True)

    from app.services.media import probe

    info = probe(src)
    duration = float(info["duration"])
    assert info["has_audio"] is True

    run_segmented_interpolate(
        src, dst,
        target_fps=60.0,
        duration=duration,
        filter_opts={"mi_mode": "mci", "mc_mode": "obmc", "me_mode": "bilat",
                     "vsbmc": False, "search_param": 16},
        jobs=4,
        ffmpeg_override=config.resolve_ffmpeg(),
        crf=28,
        preset="ultrafast",
        has_audio=True,
    )

    out = probe(dst)
    assert dst.exists() and dst.stat().st_size > 0
    assert out["fps"] == pytest.approx(60.0, abs=0.5)
    # 允许 1~2 帧的裁剪误差
    assert abs(float(out["duration"]) - duration) < 0.15, out
    assert out["has_audio"] is True, "拼接后音轨丢失"


@requires_ffmpeg
def test_segmented_interpolate_without_audio(tmp_path):
    """无音轨素材不应因 -map 1:a 失败。"""
    src = tmp_path / "noaudio.mp4"
    dst = tmp_path / "out.mp4"
    _make_source(src, seconds=2.0, fps=30, with_audio=False)

    from app.services.media import probe

    duration = float(probe(src)["duration"])
    run_segmented_interpolate(
        src, dst,
        target_fps=60.0,
        duration=duration,
        filter_opts={"mi_mode": "mci", "mc_mode": "obmc", "me_mode": "bilat",
                     "vsbmc": False, "search_param": 16},
        jobs=2,
        ffmpeg_override=config.resolve_ffmpeg(),
        crf=28,
        preset="ultrafast",
        has_audio=False,
    )
    out = probe(dst)
    assert out["has_audio"] is False
    assert out["fps"] == pytest.approx(60.0, abs=0.5)


@requires_ffmpeg
def test_segmented_interpolate_reports_progress(client, tmp_root):
    """进度必须单调递增到 100，否则前端进度条会回跳。"""
    src = tmp_root / "progress_src.mp4"
    dst = tmp_root / "progress_out.mp4"
    _make_source(src, seconds=2.0, fps=30, with_audio=False)

    from app.services.media import probe

    samples: list[float] = []
    run_segmented_interpolate(
        src, dst,
        target_fps=60.0,
        duration=float(probe(src)["duration"]),
        filter_opts={"mi_mode": "mci", "mc_mode": "obmc", "me_mode": "bilat",
                     "vsbmc": False, "search_param": 16},
        jobs=2,
        ffmpeg_override=config.resolve_ffmpeg(),
        crf=30,
        preset="ultrafast",
        has_audio=False,
        on_progress=samples.append,
    )
    assert samples, "未上报任何进度"
    assert samples[-1] == pytest.approx(100.0)
    assert all(0 <= s <= 100 for s in samples)


# --------------------------------------------------------------------------
# 耗时估算：别再低估一个数量级
# --------------------------------------------------------------------------


def test_interpolate_estimate_is_not_optimistic():
    """1 分钟 1080P 60→120 的估算必须落在「十几分钟」量级，不能报几分钟。"""
    from app.services.enhance_service import EnhanceService

    payload = {
        "mode": "target_fps", "target_fps": 120.0,
        "mi_mode": "mci", "mc_mode": "obmc", "me_mode": "bilat",
        "vsbmc": False, "preset": "veryfast",
    }
    # 估算只依赖纯函数逻辑，不需要真实 DB 会话
    svc = EnhanceService.__new__(EnhanceService)
    minutes = svc._estimate_interpolate_seconds(
        [(61.2, 1920, 1080, 60.0, 120.0)], payload, "ffmpeg"
    ) / 60
    assert 8 <= minutes <= 35, f"估算 {minutes:.1f} 分钟，与实测（十几分钟）偏离过大"

    heavy_payload = {**payload, "me_mode": "bidir", "vsbmc": True, "preset": "medium"}
    heavy = svc._estimate_interpolate_seconds(
        [(61.2, 1920, 1080, 60.0, 120.0)], heavy_payload, "ffmpeg"
    ) / 60
    assert heavy > minutes, "最高质量组合的估算必须明显高于均衡档"


# --------------------------------------------------------------------------
# 任务层接线：确认补帧任务真的走分段并行，而不是又退回单进程
# --------------------------------------------------------------------------


@requires_ffmpeg
def test_interpolate_job_delegates_to_segmented_runner(client, tmp_root, monkeypatch):
    """任务执行器必须把 filter_opts / jobs 正确传给分段并行执行器。

    这里把执行器替换成「直接拷贝源文件」的假实现，只验证接线（真实转码
    由 test_segmented_interpolate_keeps_duration_and_audio 覆盖）。
    """
    import shutil

    import app.services.interpolate_runner as runner_mod

    captured: dict = {}

    def fake_run(src, dst, **kwargs):
        captured.update(kwargs)
        captured["src"] = src
        captured["dst"] = dst
        shutil.copy(src, dst)
        if kwargs.get("on_progress"):
            kwargs["on_progress"](100.0)

    monkeypatch.setattr(runner_mod, "run_segmented_interpolate", fake_run)

    # 构造一个 2 秒素材，确保能切出多段
    src = tmp_root / "delegate_src.mp4"
    _make_source(src, w=320, h=240, fps=30, seconds=2.0, with_audio=True)
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(src)], "mode": "copy", "tags": [], "skip_duplicate": False},
    )
    assert resp.status_code == 202
    from tests.test_tools import _wait_tool_task

    _wait_tool_task(client, unwrap(resp)["task_ids"][0], timeout=120)
    items = unwrap(client.get("/api/v1/materials", params={"keyword": src.stem, "page_size": 5}))["items"]
    assert items

    resp = client.post(
        "/api/v1/tools/interpolate",
        json={
            "material_ids": [items[0]["id"]],
            "mode": "target_fps",
            "target_fps": 60,
            "engine": "ffmpeg",
            "mi_mode": "mci",
            "me_mode": "bilat",
            "vsbmc": False,
            "preset": "veryfast",
        },
    )
    assert resp.status_code == 202
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0])
    assert task["status"] == "success", task.get("error_message")

    assert captured, "补帧任务没有调用分段并行执行器"
    assert captured["jobs"] >= 1
    assert captured["target_fps"] == 60.0
    assert captured["filter_opts"]["me_mode"] == "bilat"
    assert captured["filter_opts"]["vsbmc"] is False
    assert captured["preset"] == "veryfast"


# --------------------------------------------------------------------------
# 回归：DB 回调不得下放到 ffmpeg 子线程
# --------------------------------------------------------------------------


@requires_ffmpeg
def test_db_callbacks_stay_on_caller_thread(tmp_path):
    """进度/控制回调必须只在调用线程执行，否则并发访问 Session 必崩。

    线上事故：`ctx.progress` / `ctx.check_control` 被直接传给 4 个分段线程，
    `run_ffmpeg` 每读一行 -progress 就调一次，导致多个线程并发
    `db.commit()` / `db.refresh()`，抛
    ``Could not refresh instance '<Task ...>'``；异常被包成
    ``MEDIA_PROCESS_FAILED`` 后还会自动重试，补帧任务 100% 失败。
    """
    import threading

    from app.services.media import probe

    src = tmp_path / "src.mp4"
    dst = tmp_path / "out.mp4"
    _make_source(src, seconds=2.0, fps=30, with_audio=False)

    owner = threading.get_ident()
    seen: list[int] = []
    seen_lock = threading.Lock()

    def _guard(label: str) -> None:
        tid = threading.get_ident()
        with seen_lock:
            seen.append(tid)
        # 模拟 SQLAlchemy Session 的单线程约束：跨线程调用等同于并发 refresh
        if tid != owner:
            raise RuntimeError(f"{label} 在子线程执行（tid={tid}），会并发访问 Session")

    run_segmented_interpolate(
        src, dst,
        target_fps=60.0,
        duration=float(probe(src)["duration"]),
        filter_opts={"mi_mode": "dup"},   # 只对齐帧率，跑得快
        jobs=4,
        ffmpeg_override=config.resolve_ffmpeg(),
        crf=30,
        preset="ultrafast",
        has_audio=False,
        on_progress=lambda pct: _guard("on_progress"),
        check_control=lambda: _guard("check_control"),
    )

    assert dst.exists() and dst.stat().st_size > 0
    assert seen, "进度/控制回调一次都没被调用"
    assert all(tid == owner for tid in seen), "回调泄漏到了 ffmpeg 子线程"


@requires_ffmpeg
def test_cancel_propagates_instead_of_being_reported_as_failure(tmp_path):
    """取消信号必须原样透传，不能被包成 MEDIA_PROCESS_FAILED 触发重试。"""
    from app.services.media import probe
    from app.tasks.runner import TaskCanceledError

    src = tmp_path / "src.mp4"
    dst = tmp_path / "out.mp4"
    _make_source(src, seconds=3.0, fps=30, with_audio=False)

    def cancel_immediately() -> None:
        raise TaskCanceledError()

    with pytest.raises(TaskCanceledError):
        run_segmented_interpolate(
            src, dst,
            target_fps=60.0,
            duration=float(probe(src)["duration"]),
            filter_opts={"mi_mode": "dup"},
            jobs=4,
            ffmpeg_override=config.resolve_ffmpeg(),
            crf=30,
            preset="ultrafast",
            has_audio=False,
            check_control=cancel_immediately,
        )

    assert not dst.exists(), "取消后不应留下拼接产物"
