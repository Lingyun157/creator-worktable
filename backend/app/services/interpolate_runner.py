"""补帧分段并行执行器。

## 为什么需要它

`ffmpeg` 的 `minterpolate` 滤镜逐帧做双向运动估计，**不支持 slice threading**。
实测（i5/R7 级 16 线程机器，1080P 60→120fps）：

- 单进程整片处理时，ffmpeg 全程只占 **1.13 个核**，其余 15 核空转；
- 1 分钟素材需要跑 30~70 分钟，用户会以为任务卡死。

由于滤镜本身无法并行，唯一可行的提速方式是**把时间轴切成 N 段，
每段起一个独立 ffmpeg 进程**，最后用 concat demuxer 无缝拼接：

    实测 6 秒素材（1080P 60→120fps, obmc+bilat+vsbmc=0, veryfast）
    单进程串行      194s
    2 段并行        137s  (1.42x)
    4 段并行        101s  (1.93x)
    8 段并行         84s  (2.30x)

拼接正确性已用 `ffprobe -count_frames` 验证：4 段各 177 帧，拼接后 708 帧，
帧率恒为 120fps，无丢帧错位。

## 音画同步

`minterpolate` 在每段起点会固定丢弃 2~3 帧，若不处理，N 段累积误差会让
音轨逐渐偏移。这里给每段多取 `margin`（默认 0.15s）的尾巴，最后统一
`-t 源时长` 裁齐：误差被压缩成段边界上毫秒级的重复帧，总时长精确等于源时长。

## 线程与数据库会话

`on_progress` / `check_control` 来自任务上下文，内部会 `db.refresh()`、
`db.commit()`。SQLAlchemy 的 `Session` 非线程安全，绝不能让多个 ffmpeg
子线程并发调用（否则抛 `Could not refresh instance ...`，任务被误判为
处理失败并自动重试）。因此这里让子线程只跑 ffmpeg、只更新内存中的进度，
进度上报与暂停/取消检查统一由调用线程在轮询循环里串行执行；取消/失败时
通过 `abort` 事件通知子线程立即终止，避免线程池 `shutdown(wait=True)` 干等。
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any, Callable

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services import media as media_service

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float], None]
ControlCallback = Callable[[], None]

# 片段结尾多取的余量（秒），抵消 minterpolate 在片段起点的固定丢帧
SEGMENT_MARGIN = 0.15

# 单个任务最多并行几个 ffmpeg 进程（每个约占 1 核 + 300~500MB 内存）
MAX_PARALLEL = 8

# 全局限流：多个补帧任务同时排队时，避免把整机 CPU/内存打满
_SLOT_LOCK = threading.Lock()
_SLOTS: threading.Semaphore | None = None


class _AbortSegment(Exception):
    """内部中止信号：让子线程的 ffmpeg 收尾，且全程不触碰数据库。"""


def _slot_pool() -> threading.Semaphore:
    """全进程共享的「同时可运行的 ffmpeg 数」信号量。"""
    global _SLOTS
    with _SLOT_LOCK:
        if _SLOTS is None:
            cores = os.cpu_count() or 4
            _SLOTS = threading.Semaphore(max(2, min(MAX_PARALLEL, cores - 2)))
        return _SLOTS


def _parallel_cap(width: int | None, height: int | None) -> int:
    """按像素数给出「同时运行的 ffmpeg 进程数」硬上限。

    实测 5120×2880 素材：4 个 minterpolate 进程并行会把 16GiB 内存打满
    （峰值 15.74GiB），其中 2 个报 ``libx264 -22 / Nothing was written``，
    任务必然失败。minterpolate 单进程内存与像素数近似成正比，高分辨率下
    宁可单进程慢一点，也不能让并发把内存打爆。
    """
    pixels = (width or 1920) * (height or 1080)
    if pixels >= 3840 * 2160:      # 4K 及以上（含 5K/8K）：只允许单进程
        return 1
    if pixels >= 2560 * 1440:      # 1440P ~ 4K：最多 2 段
        return 2
    return MAX_PARALLEL


def resolve_parallelism(
    width: int | None,
    height: int | None,
    duration: float | None = None,
    requested: int | None = None,
) -> int:
    """决定并行段数：受核数、分辨率（内存）、素材时长共同约束。"""
    cap = _parallel_cap(width, height)
    if requested is not None and requested > 0:
        # 用户显式指定也不能突破分辨率硬上限，否则高分辨率会 OOM 失败
        return max(1, min(int(requested), MAX_PARALLEL, cap))

    cores = os.cpu_count() or 4
    base = max(2, min(MAX_PARALLEL, cores // 2))

    pixels = (width or 1920) * (height or 1080)
    if pixels >= 3840 * 2160:      # 4K：解码与帧缓冲压力大，减半
        base = max(2, base // 2)
    elif pixels <= 1280 * 720:     # 720P 及以下：可以多开
        base = min(12, base + 2)

    # 素材太短时切太碎没有收益（每段固定开销 ~2s），至少保证每段 0.75 秒
    if duration and duration > 0:
        base = min(base, max(1, int(duration // 0.75)))
    return max(1, min(base, cap))


def run_segmented_interpolate(
    src: Path,
    dst: Path,
    *,
    target_fps: float,
    duration: float,
    filter_opts: dict[str, Any],
    jobs: int,
    ffmpeg_override: str | None = None,
    crf: int = 18,
    preset: str = "veryfast",
    has_audio: bool = True,
    on_progress: ProgressCallback | None = None,
    check_control: ControlCallback | None = None,
) -> None:
    """分段并行补帧，输出到 `dst`（含源音轨）。

    `jobs <= 1` 时退化为单进程整片处理。
    """
    if duration <= 0:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "无法读取素材时长，不能分段补帧")

    if jobs <= 1:
        _run_single(
            src, dst,
            target_fps=target_fps, duration=duration, filter_opts=filter_opts,
            ffmpeg_override=ffmpeg_override, crf=crf, preset=preset,
            has_audio=has_audio, on_progress=on_progress, check_control=check_control,
        )
        return

    work_dir = dst.parent / f".interp_{uuid.uuid4().hex[:8]}"
    work_dir.mkdir(parents=True, exist_ok=True)

    seg_len = duration / jobs
    segments = [
        (i * seg_len, seg_len) for i in range(jobs)
    ]
    # 最后一段吃掉浮点误差，避免结尾缺几帧
    last_start, last_len = segments[-1]
    segments[-1] = (last_start, max(duration - last_start, 0.1))

    lock = threading.Lock()
    done_ratio = [0.0] * jobs      # 每段完成比例 0~1
    seg_paths: list[Path] = [work_dir / f"seg_{i:03d}.mp4" for i in range(jobs)]
    abort = threading.Event()

    def _report(index: int, pct: float) -> None:
        """子线程只更新内存比例；DB 相关回调统一留给调用线程。"""
        with lock:
            done_ratio[index] = max(0.0, min(pct / 100.0, 1.0))

    def _overall() -> float:
        with lock:
            return sum(done_ratio) / jobs

    def _abort_check() -> None:
        # 仅由子线程执行：不碰 Session，只负责让 run_ffmpeg 走 finally 杀掉子进程
        if abort.is_set():
            raise _AbortSegment()

    def _work(index: int) -> Path:
        start, length = segments[index]
        args = media_service.build_interpolate_segment_args(
            src,
            seg_paths[index],
            start=start,
            duration=length,
            target_fps=target_fps,
            margin=SEGMENT_MARGIN,
            crf=crf,
            preset=preset,
            **filter_opts,
        )
        slots = _slot_pool()
        slots.acquire()
        try:
            try:
                media_service.run_ffmpeg(
                    args,
                    duration=length + SEGMENT_MARGIN,
                    on_progress=lambda p, i=index: _report(i, p),
                    check_control=_abort_check,
                    override=ffmpeg_override,
                    timeout=7200,
                )
            except _AbortSegment:
                # 被主线程中止：不把信号冒到 fut.result()，由主线程统一抛出真实原因
                pass
        finally:
            slots.release()
        return seg_paths[index]

    logger.info("[补帧] %s 分段并行：%d 段 × %.2fs", dst.name, jobs, seg_len)
    try:
        with ThreadPoolExecutor(max_workers=jobs, thread_name_prefix="interp") as pool:
            futures = {pool.submit(_work, i): i for i in range(jobs)}
            pending = set(futures)
            last_reported = [-1.0]
            try:
                while pending:
                    # 所有涉及 SQLAlchemy Session 的回调都只在调用线程执行。
                    # Session 非线程安全：过去把 check_control/progress 直接下放给
                    # 4 个 ffmpeg 线程并发 refresh/commit，会抛
                    # "Could not refresh instance '<Task ...>'"，被误报成
                    # MEDIA_PROCESS_FAILED 后触发自动重试，补帧任务必然失败。
                    if check_control:
                        check_control()
                    pct = min(_overall() * 97.0, 97.0)  # 留 3% 给 concat + 音轨封装
                    if on_progress and pct != last_reported[0]:
                        last_reported[0] = pct
                        on_progress(pct)
                    done, pending = wait(
                        pending, timeout=0.4, return_when=FIRST_COMPLETED
                    )
                    for fut in done:
                        idx = futures[fut]
                        try:
                            path = fut.result()
                        except AppError:
                            raise
                        except Exception as exc:  # noqa: BLE001 - 统一转换
                            raise AppError(
                                ErrorCode.MEDIA_PROCESS_FAILED,
                                f"补帧片段 {idx + 1}/{jobs} 处理失败：{exc}",
                            ) from exc
                        if not path.exists() or path.stat().st_size == 0:
                            raise AppError(
                                ErrorCode.MEDIA_PROCESS_FAILED,
                                f"补帧片段 {idx + 1}/{jobs} 未产生有效输出",
                            )
            except BaseException:  # noqa: BLE001 - 取消/失败都要让其余 ffmpeg 立刻收尾
                abort.set()
                raise
        _concat_and_mux(
            seg_paths, src, dst,
            duration=duration,
            has_audio=has_audio,
            ffmpeg_override=ffmpeg_override,
            work_dir=work_dir,
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    if on_progress:
        on_progress(100.0)
    logger.info("[补帧] 完成：%s（%d 段并行）", dst.name, jobs)


def _run_single(
    src: Path,
    dst: Path,
    *,
    target_fps: float,
    duration: float,
    filter_opts: dict[str, Any],
    ffmpeg_override: str | None,
    crf: int,
    preset: str,
    has_audio: bool,
    on_progress: ProgressCallback | None,
    check_control: ControlCallback | None,
) -> None:
    """单进程整片补帧（jobs=1 或素材过短时）。"""
    args = media_service.build_interpolate_args(
        src,
        dst,
        target_fps=target_fps,
        crf=crf,
        preset=preset,
        audio_copy=has_audio,
        **filter_opts,
    )
    media_service.run_ffmpeg(
        args,
        duration=duration,
        on_progress=on_progress,
        check_control=check_control,
        override=ffmpeg_override,
        timeout=14400,
    )


def _concat_and_mux(
    seg_paths: list[Path],
    src: Path,
    dst: Path,
    *,
    duration: float,
    has_audio: bool,
    ffmpeg_override: str | None,
    work_dir: Path,
) -> None:
    """拼接片段并回填源音轨，用 `-t` 把总时长裁齐到源时长。"""
    list_file = work_dir / "concat.txt"
    # concat demuxer 在 Windows 上必须用正斜杠，且单引号需转义
    lines = []
    for p in seg_paths:
        safe = p.as_posix().replace("'", r"'\''")
        lines.append(f"file '{safe}'")
    list_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    exe = media_service.require_ffmpeg(ffmpeg_override)
    base = [exe, "-y", "-hide_banner", "-nostdin", "-v", "error"]

    if has_audio:
        cmd = [
            *base,
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-i", str(src),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c", "copy",
            "-t", f"{duration:.3f}",
            "-movflags", "+faststart",
            str(dst),
        ]
    else:
        cmd = [
            *base,
            "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c", "copy",
            "-t", f"{duration:.3f}",
            "-movflags", "+faststart",
            str(dst),
        ]

    import subprocess

    logger.debug("[补帧] 拼接：%s", " ".join(cmd[:8]) + " ...")
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=1800, check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"拼接补帧片段失败：{exc}") from exc

    if proc.returncode != 0 or not dst.exists() or dst.stat().st_size == 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-3:])
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"拼接补帧片段失败：{tail or '未知错误'}")
