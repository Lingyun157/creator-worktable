"""各类任务的实际执行逻辑。

每个 handler 接收 `(TaskContext, params)`，返回结果字典（写入 Task.result）。
handler 内部频繁调用 `ctx.progress()` 与 `ctx.check_control()` 以支持实时进度、
暂停与取消。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.core.config import config
from app.core.constants import (
    PLATFORM_NAMES,
    ErrorCode,
    MediaType,
    Platform,
    QualityCode,
    TaskStatus,
)
from app.core.errors import AppError, tool_unavailable, validation_error
from app.core.utils import (
    ensure_dir,
    human_size,
    render_naming_template,
    unique_path,
    validate_target_dir,
)
from app.db.models import Backup, DownloadRecord, Material
from app.services import media as media_service
from app.services.dedup_service import DedupService
from app.services.material_service import MaterialService
from app.services.settings_service import SettingsService
from app.tasks.runner import TaskCanceledError, TaskContext

logger = logging.getLogger(__name__)

# 清晰度 -> 最大高度（yt-dlp 的 height 过滤）
QUALITY_HEIGHT = {
    QualityCode.ORIGINAL: None,
    QualityCode.Q4K: 2160,
    QualityCode.Q1080P: 1080,
    QualityCode.Q720P: 720,
    QualityCode.Q480P: 480,
    QualityCode.Q360P: 360,
}


# ==========================================================================
# 下载
# ==========================================================================


def _friendly_download_error(raw: str) -> str:
    """把 yt-dlp 的原始错误翻译成用户能据此行动的中文提示。"""
    message = f"下载失败：{raw}"
    lowered = raw.lower()
    if "412" in raw or "precondition failed" in lowered:
        return (
            f"{message}\n平台风控拦截（HTTP 412）：请在「设置 → 下载」中填写对应平台的 Cookie "
            "（浏览器登录后复制）并重试。"
        )
    if "403" in raw or "forbidden" in lowered:
        return f"{message}\n平台拒绝访问（403）：可能需要登录凭证（Cookie）或该内容有访问限制。"
    if "404" in raw or "not found" in lowered:
        return f"{message}\n作品可能已被删除或链接已失效。"
    if "timed out" in lowered or "timeout" in lowered:
        return f"{message}\n网络超时，请检查网络后重试。"
    return message


def _try_native_video_download(
    ctx: TaskContext,
    record: DownloadRecord | None,
    params: dict[str, Any],
    target_dir: Path,
    name: str,
    quality: str,
    cookies: str | None,
    timeout: int,
    platform: str,
    media_type: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """尝试走原生平台通道下载视频。

    返回 `(结果字典 | None, 原生通道失败原因 | None)`：
    - 不适用（非 B站/抖音 / 非视频 / 缺少内部标识）→ `(None, None)`，静默交给 yt-dlp；
    - 适用但失败 → `(None, 原因)`，原因会并入最终错误信息，避免把 yt-dlp 的
      二次失败当成根因上报（例如真实原因是 CDN 断流，却被报成 412 风控）。
    """
    if media_type != MediaType.VIDEO:
        return None, None

    # 模拟模式（离线演示 / 自动化测试）下绝不发起真实网络请求。
    # 这条守卫必须在最前面：下面的 BV 号兜底反查即使 item_extra 为空也会命中，
    # 若不拦住，MOCK_MODE 下依然会真实下载上百 MB 的视频。
    if config.mock_mode:
        return None, None

    extra = params.get("item_extra") or {}
    native = extra.get("native")

    # ---- B站原生通道 ----
    if platform == Platform.BILIBILI:
        from app.services.parsers import bilibili_api

        bvid = extra.get("bvid")
        cid = extra.get("cid")

        # 兜底：历史记录 / 无 item_extra 时，按 BV 号反查 cid，避免白白降级到 yt-dlp
        if not (bvid and cid):
            fallback_bvid, fallback_cid = bilibili_api.resolve_bvid_cid(
                url=str(params.get("url") or ""),
                content_id=str(params.get("content_id") or ""),
                item_index=params.get("item_index"),
                cookies=cookies,
                timeout=timeout,
            )
            bvid = bvid or fallback_bvid
            cid = cid or fallback_cid
            if bvid and not cid:
                logger.warning("B站原生通道：已识别 %s 但未能取到 cid，降级 yt-dlp", bvid)

        if bvid and cid:
            target = target_dir / f"{name}.mp4"

            def on_progress(percent: float, done: int, total: int, speed: int | None, eta: float | None) -> None:
                ctx.progress(percent, downloaded_bytes=done, total_bytes=total, speed=speed, eta=eta)
                if record is not None:
                    record.progress = ctx.task.progress

            # ① 优先 DASH：可拿到 60fps / 高清晰度原画，需 ffmpeg 合流
            #    （清晰度与水印无关：UP 主投稿水印会烧录进所有档位）
            if config.resolve_ffmpeg():
                try:
                    ctx.progress(1, title="正在解析 B站 DASH 播放地址")
                    path, actual_quality, size, fps = bilibili_api.download_dash(
                        bvid=str(bvid),
                        cid=int(cid),
                        target=target,
                        quality=quality,
                        cookies=cookies,
                        timeout=timeout,
                        on_progress=on_progress,
                        check_control=ctx.check_control,
                    )
                    logger.info("B站 DASH 下载完成：%s（%d 字节，清晰度 %s，%.0ffps）", path.name, size, actual_quality, fps)
                    return _finalize_download(ctx, record, params, path, actual_quality), None
                except (AppError, TaskCanceledError):
                    raise
                except Exception as exc:  # noqa: BLE001 - DASH 失败时降级渐进流兜底
                    reason = str(exc)
                    logger.warning("B站 DASH 下载失败，尝试渐进流兜底：%s", reason)

            # ② 渐进流兜底：fnval=0 单文件直链，封顶 30fps，无需 ffmpeg
            try:
                ctx.progress(1, title="正在解析 B站 播放地址")
                path, actual_quality, size = bilibili_api.download_progressive(
                    bvid=str(bvid),
                    cid=int(cid),
                    target=target,
                    quality=quality,
                    cookies=cookies,
                    timeout=timeout,
                    on_progress=on_progress,
                    check_control=ctx.check_control,
                )
            except (AppError, TaskCanceledError):
                raise
            except Exception as exc:  # noqa: BLE001 - 原生通道失败时降级到 yt-dlp
                reason = str(exc)
                logger.warning("B站原生下载失败，尝试 yt-dlp：%s", reason)
                return None, reason

            logger.info("B站原生下载完成：%s（%d 字节，清晰度 %s）", path.name, size, actual_quality)
            return _finalize_download(ctx, record, params, path, actual_quality), None

    # ---- 抖音原生通道 ----
    if platform == Platform.DOUYIN and native == "douyin" and (
        extra.get("direct_url") or extra.get("quality_urls")
    ):
        from app.services.parsers import douyin_api

        # 解析阶段已把 video.bit_rate 的各档位直链写入 quality_urls；
        # 过去这里固定用 video.play_addr（默认低清 1024x576），导致
        # 1080P / 原画选择完全不生效。旧解析记录没有该字段时回退单一直链。
        quality_urls = extra.get("quality_urls") or {}
        chosen_url = (
            quality_urls.get(str(quality))
            or quality_urls.get(QualityCode.ORIGINAL)
            or extra.get("direct_url")
        )
        if not chosen_url:
            return None, "抖音解析结果缺少可用直链"

        target = target_dir / f"{name}.mp4"

        def on_progress(percent: float, done: int, total: int, speed: int | None, eta: float | None) -> None:
            ctx.progress(percent, downloaded_bytes=done, total_bytes=total, speed=speed, eta=eta)
            if record is not None:
                record.progress = ctx.task.progress

        try:
            ctx.progress(1, title="正在下载抖音视频（无水印）")
            logger.info("抖音原生下载：请求清晰度 %s", quality)
            path, size = douyin_api.download_direct(
                direct_url=str(chosen_url),
                target=target,
                cookies=cookies,
                timeout=timeout,
                on_progress=on_progress,
                check_control=ctx.check_control,
            )
        except (AppError, TaskCanceledError):
            raise
        except Exception as exc:  # noqa: BLE001 - 原生通道失败时降级到 yt-dlp
            reason = str(exc)
            logger.warning("抖音原生下载失败，尝试 yt-dlp：%s", reason)
            return None, reason

        logger.info("抖音原生下载完成：%s（%d 字节）", path.name, size)
        return _finalize_download(ctx, record, params, path, quality), None

    return None, None


def handle_download(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    db = ctx.db
    record: DownloadRecord | None = db.get(DownloadRecord, ctx.task.ref_id) if ctx.task.ref_id else None
    settings = SettingsService(db)
    materials = MaterialService(db)

    media_type = params.get("media_type") or MediaType.VIDEO
    quality = params.get("quality") or QualityCode.ORIGINAL
    platform = params.get("platform") or Platform.LOCAL
    author = params.get("author") or ""
    title = params.get("item_title") or ctx.task.title or "未命名素材"

    if record is not None:
        record.status = TaskStatus.RUNNING
        record.is_mock = False
        db.flush()

    target_dir = materials.resolve_target_dir(
        platform=platform,
        media_type=media_type,
        category_id=params.get("category_id"),
        save_dir=params.get("save_dir"),
    )

    template = params.get("naming_template") or settings.naming_template()
    name, _unknown = render_naming_template(
        template,
        title=title,
        author=author,
        quality=quality,
        platform=PLATFORM_NAMES.get(platform, ""),
        index=params.get("item_index"),
        content_id=params.get("content_id") or "",
    )

    item_url = params.get("url") or (record.url if record else "")
    cookies = settings.get("download.cookie_bilibili" if platform == Platform.BILIBILI else "download.cookie_douyin")
    user_agent = settings.get("download.user_agent")
    timeout = settings.request_timeout()

    if media_type == MediaType.IMAGE:
        return _download_cover(ctx, record, params, target_dir, name)

    # ① 原生通道：B站渐进式 MP4 直链（无需 ffmpeg 合流，实测最高 720P）
    native_result, native_error = _try_native_video_download(
        ctx, record, params, target_dir, name, quality, cookies, timeout, platform, media_type
    )
    if native_result is not None:
        return native_result

    from app.services.parsers import ytdlp

    # ② 模拟模式：不产生伪造素材文件，明确标记 is_mock，避免污染素材库
    if config.mock_mode or not ytdlp.is_available():
        ctx.progress(100)
        if record is not None:
            record.status = TaskStatus.SUCCESS
            record.quality = quality
            record.progress = 100.0
            record.finished_at = datetime.now()
            record.is_mock = True
            record.error_message = "模拟模式：未检测到可用的真实下载通道，未产生实际文件"
            db.commit()
        logger.warning("任务 %s 处于模拟模式（无可用真实下载通道）", ctx.task.id)
        return {
            "material_ids": [],
            "output_paths": [],
            "file_size": 0,
            "is_mock": True,
            "message": (
                "模拟模式：未产生实际文件。B站可配置 Cookie 后使用原生通道；"
                "抖音需要 Cookie，或在「设置」中配置 yt-dlp 路径。"
            ),
        }

    if media_type == MediaType.AUDIO:
        guessed_ext = "mp3"
        fmt = "bestaudio/best"
        extra_args = ["-x", "--audio-format", "mp3", "--audio-quality", "0"]
    else:
        guessed_ext = "mp4"
        height = QUALITY_HEIGHT.get(quality)
        fmt = (
            f"bestvideo[height<={height}]+bestaudio/best[height<={height}]/best"
            if height
            else "bestvideo+bestaudio/best"
        )
        extra_args = ["--remux-video", "mp4"]

    out_template = str(target_dir / f"{name}.%(ext)s")

    def on_progress(percent: float, downloaded: int | None, total: int | None, speed: int | None, eta: float | None) -> None:
        ctx.progress(
            percent,
            downloaded_bytes=downloaded or 0,
            total_bytes=total or 0,
            speed=speed,
            eta=eta,
        )
        if record is not None:
            record.progress = ctx.task.progress
            db.flush()

    try:
        produced = ytdlp.download(
            item_url,
            out_template,
            fmt=fmt,
            timeout=timeout,
            cookies=cookies,
            user_agent=user_agent,
            extra_args=extra_args,
            on_progress=on_progress,
            check_control=ctx.check_control,
        )
    except RuntimeError as exc:
        message = _friendly_download_error(str(exc))
        if native_error:
            # 原生通道才是第一顺位的真实通道，其失败原因更有诊断价值
            message = f"{message}\n（原生通道同样失败：{native_error}）"
        raise AppError(ErrorCode.DOWNLOAD_FAILED, message) from exc

    produced_path = Path(produced)
    if not produced_path.exists():
        raise AppError(ErrorCode.DOWNLOAD_FAILED, "下载完成但未找到产出文件")

    final_path = produced_path
    if produced_path.stem != name:
        try:
            final_path = unique_path(produced_path.with_name(f"{name}{produced_path.suffix}"))
            produced_path.rename(final_path)
        except OSError:
            final_path = produced_path

    return _finalize_download(ctx, record, params, final_path, quality)


def _download_cover(
    ctx: TaskContext,
    record: DownloadRecord | None,
    params: dict[str, Any],
    target_dir: Path,
    name: str,
) -> dict[str, Any]:
    """封面单独走 HTTP 下载（yt-dlp 不负责封面）。"""
    db = ctx.db
    cover_url = params.get("cover_url")
    if not cover_url:
        raise AppError(ErrorCode.DOWNLOAD_FAILED, "该素材没有可用的封面地址")

    ext = ".jpg"
    raw_ext = Path(cover_url.split("?")[0]).suffix.lower()
    if raw_ext in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = raw_ext

    out_path = unique_path(target_dir / f"{name}{ext}")
    ctx.progress(10)
    try:
        with httpx.stream("GET", cover_url, timeout=30, follow_redirects=True) as resp:
            resp.raise_for_status()
            total = int(resp.headers.get("content-length") or 0)
            downloaded = 0
            with out_path.open("wb") as fh:
                for chunk in resp.iter_bytes(64 * 1024):
                    ctx.check_control()
                    fh.write(chunk)
                    downloaded += len(chunk)
                    if total:
                        ctx.progress(min(downloaded / total * 90 + 10, 99))
    except httpx.HTTPError as exc:
        raise AppError(ErrorCode.DOWNLOAD_FAILED, f"封面下载失败：{exc}") from exc

    return _finalize_download(ctx, record, params, out_path, QualityCode.ORIGINAL, media_type=MediaType.IMAGE)


def _finalize_download(
    ctx: TaskContext,
    record: DownloadRecord | None,
    params: dict[str, Any],
    path: Path,
    quality: str,
    media_type: str | None = None,
) -> dict[str, Any]:
    """下载后处理：探测元数据、生成封面、入库、更新记录。"""
    db = ctx.db
    settings = SettingsService(db)
    materials = MaterialService(db)
    resolved_type = media_type or params.get("media_type") or MediaType.VIDEO

    ctx.progress(96)
    size = path.stat().st_size if path.exists() else 0
    duration = params.get("duration")
    width = height = None
    if resolved_type != MediaType.IMAGE:
        info = media_service.probe(path, settings.ffmpeg_path())
        if info:
            duration = info.get("duration") or duration
            width = info.get("width")
            height = info.get("height")

    cover_path = None
    if resolved_type == MediaType.VIDEO and config.thumbnail_path:
        cover_file = config.thumbnail_path / f"dl_{path.stem[:40]}_{ctx.task.id}.jpg"
        if media_service.make_thumbnail(path, cover_file, 640, 360, settings.ffmpeg_path(), "video"):
            cover_path = str(cover_file)

    material = None
    if params.get("auto_add_to_library", True):
        tags = params.get("tags") or []
        material = materials.create_material(
            file_path=path,
            title=params.get("item_title") or path.stem,
            platform=params.get("platform") or Platform.LOCAL,
            media_type=resolved_type,
            author=params.get("author") or "",
            category_id=params.get("category_id"),
            tags=tags,
            source_url=params.get("url"),
            source_id=params.get("content_id"),
            quality=quality,
            duration=duration,
            width=width,
            height=height,
            cover_path=cover_path,
            cover_url=params.get("cover_url"),
            downloaded_at=datetime.now(),
            probe=False,
            commit=False,
        )
        ctx.link_material(material.id)

    if record is not None:
        record.status = TaskStatus.SUCCESS
        record.quality = quality
        record.progress = 100.0
        record.file_path = str(path)
        record.file_size = size
        record.duration = duration
        record.material_id = material.id if material else None
        record.error_code = None
        record.error_message = None
        record.is_mock = False
        record.finished_at = datetime.now()
    db.flush()

    ctx.progress(100)
    return {
        "material_ids": [material.id] if material else [],
        "output_paths": [str(path)],
        "file_size": size,
        "file_name": path.name,
    }


# ==========================================================================
# 本地素材导入
# ==========================================================================


def handle_import(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    db = ctx.db
    materials = MaterialService(db)
    source_paths: list[str] = params.get("paths") or []
    mode = params.get("mode", "copy")
    category_id = params.get("category_id")
    tags = params.get("tags") or []
    skip_duplicate = params.get("skip_duplicate", True)

    files = materials.collect_import_files(source_paths, recursive=params.get("recursive", True))
    total = len(files)
    if total == 0:
        return {"material_ids": [], "output_paths": [], "file_size": 0, "scanned": 0, "skipped": 0}

    target_dir = materials.resolve_target_dir(category_id=category_id, platform=Platform.LOCAL)
    if mode == "reference":
        target_dir = Path(".")

    created: list[int] = []
    skipped = 0
    total_size = 0
    for index, source in enumerate(files, start=1):
        ctx.check_control()
        try:
            material = materials.import_one(
                source,
                mode=mode,
                category_id=category_id,
                tags=tags,
                skip_duplicate=skip_duplicate,
                target_dir=target_dir,
            )
        except AppError as exc:
            logger.warning("导入失败：%s（%s）", source, exc.message)
            skipped += 1
            continue
        if material is None:
            skipped += 1
        else:
            created.append(material.id)
            total_size += material.file_size
        ctx.step(index, total, title=f"导入中（{index}/{total}）：{source.name}")

    db.commit()

    # 拖放上传的暂存文件在登记完成后即可回收；目录导入没有 upload_ids，跳过。
    # 失败 / 取消的任务不会走到这里，暂存文件保留以便重新提交。
    if params.get("upload_ids"):
        from app.services import upload_service

        for uid in params["upload_ids"]:
            upload_service.delete(str(uid))

    return {
        "material_ids": created,
        "output_paths": [],
        "file_size": total_size,
        "scanned": total,
        "imported": len(created),
        "skipped": skipped,
    }


# ==========================================================================
# 媒体工具
# ==========================================================================


def handle_convert(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    return _run_per_material(ctx, params, _convert_one)


def handle_trim(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    return _run_per_material(ctx, params, _trim_one, single=True)


def handle_extract_audio(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    return _run_per_material(ctx, params, _extract_audio_one)


def handle_compress(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    return _run_per_material(ctx, params, _compress_one)


def handle_upscale(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """视频超分辨率（13.10）。"""
    return _run_per_material(ctx, params, _upscale_one)


def handle_interpolate(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """视频补帧（13.11）。"""
    return _run_per_material(ctx, params, _interpolate_one)


def _external_ai_run(
    ctx,
    settings,
    materials,
    kind: str,
    args: list[str],
    *,
    output_path: Path,
) -> None:
    """执行外部 AI 程序（Real-ESRGAN / RIFE 等），失败时抛出可读错误。"""
    logger.info("[%s] 调用外部 AI 程序：%s", ctx.task.id, " ".join(args[:4]) + " ...")
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3600,
            check=False,
        )
    except FileNotFoundError as exc:
        raise tool_unavailable([Path(args[0]).name]) from exc
    except subprocess.SubprocessError as exc:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"外部 AI 程序执行失败：{exc}") from exc

    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or "").strip().splitlines()[-5:])
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"外部 AI 程序返回错误：{tail or proc.returncode}")
    if not output_path.exists():
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "外部 AI 程序未生成输出文件，请检查参数模板")


def _upscale_one(ctx, params, material, settings, materials, output_dir, index, total):
    """单个素材的超分处理：AI 引擎优先，缺失时按 auto 降级到 ffmpeg。"""
    from app.services.enhance_service import EnhanceService

    enhance = EnhanceService(ctx.db)
    source = Path(material.file_path)
    out_dir = _out_dir_for(settings, material, output_dir)
    engine = str(params.get("engine") or "auto")
    if engine == "auto":
        engine = "ai" if enhance._bin_for("upscale") else "ffmpeg"  # noqa: SLF001 - 同包内部协作

    scale = float(params.get("scale") or 2.0)
    out_path = unique_path(out_dir / f"{material.title}_超分{scale:g}x.mp4")
    info = media_service.probe(source, settings.ffmpeg_path())
    duration = float(info.get("duration") or material.duration or 0) or None

    if engine == "ai":
        cmd = enhance.build_ai_command(
            "upscale", source, out_path, scale=scale, model=str(params.get("model") or "balanced")
        )
        _external_ai_run(ctx, settings, materials, "upscale", cmd, output_path=out_path)
    else:
        args = media_service.build_upscale_args(
            source,
            out_path,
            scale=scale,
            target_width=params.get("target_width"),
            target_height=params.get("target_height"),
            sharpen=bool(params.get("sharpen", True)),
            crf=int(params.get("crf", 18)),
            preset=str(params.get("preset") or "medium"),
        )
        base = (index - 1) / total * 100
        span = 100 / total
        media_service.run_ffmpeg(
            args,
            duration=duration,
            on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
            check_control=ctx.check_control,
            override=settings.ffmpeg_path(),
        )

    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（超分 {scale:g}x）",
        add_to_library=params.get("add_to_library", True),
    )
    return ([mid] if mid else []), str(out_path), size


def _interpolate_one(ctx, params, material, settings, materials, output_dir, index, total):
    """单个素材的补帧处理。"""
    from app.services.enhance_service import EnhanceService

    enhance = EnhanceService(ctx.db)
    source = Path(material.file_path)
    out_dir = _out_dir_for(settings, material, output_dir)
    engine = str(params.get("engine") or "auto")
    if engine == "auto":
        engine = "ai" if enhance._bin_for("interpolate") else "ffmpeg"  # noqa: SLF001

    # 执行阶段重新探测真实帧率，保证 multiplier 模式准确
    info = media_service.probe(source, settings.ffmpeg_path())
    source_fps = float(info.get("fps") or 0)
    if params.get("mode") == "target_fps":
        target_fps = float(params["target_fps"])
    else:
        multiplier = float(params.get("multiplier") or 2.0)
        if source_fps <= 0:
            source_fps = float(params.get("source_fps") or 30.0)
        target_fps = round(source_fps * multiplier, 3)
    if target_fps <= 0 or target_fps > 480:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"目标帧率超出范围（1~480）：{target_fps}")

    out_path = unique_path(out_dir / f"{material.title}_补帧{target_fps:g}fps.mp4")
    duration = float(info.get("duration") or material.duration or 0) or None

    if engine == "ai":
        cmd = enhance.build_ai_command(
            "interpolate", source, out_path, model=str(params.get("model") or "balanced")
        )
        _external_ai_run(ctx, settings, materials, "interpolate", cmd, output_path=out_path)
    else:
        # minterpolate 不支持多线程，单进程只能吃 1 个核。
        # 按核数/分辨率把时间轴切段、多进程并行，是唯一有效的提速手段。
        from app.services.interpolate_runner import resolve_parallelism, run_segmented_interpolate

        filter_opts = {
            "mi_mode": str(params.get("mi_mode") or "mci"),
            "mc_mode": str(params.get("mc_mode") or "obmc"),
            "me_mode": str(params.get("me_mode") or "bilat"),
            "vsbmc": bool(params.get("vsbmc", False)),
            "search_param": int(params.get("search_param") or 16),
        }
        requested = params.get("parallel")
        jobs = resolve_parallelism(
            info.get("width"), info.get("height"), duration,
            int(requested) if requested else None,
        )
        base = (index - 1) / total * 100
        span = 100 / total
        if duration is None:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "无法读取素材时长，不能执行补帧")
        run_segmented_interpolate(
            source,
            out_path,
            target_fps=target_fps,
            duration=float(duration),
            filter_opts=filter_opts,
            jobs=jobs,
            ffmpeg_override=settings.ffmpeg_path(),
            crf=int(params.get("crf", 18)),
            preset=str(params.get("preset") or "veryfast"),
            has_audio=bool(info.get("has_audio", True)),
            on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
            check_control=ctx.check_control,
        )

    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（补帧 {target_fps:g}fps）",
        add_to_library=params.get("add_to_library", True),
    )
    return ([mid] if mid else []), str(out_path), size


# ==========================================================================
# GPT 二次元图去噪（调用 D:\gpt洗图 的独立 venv）
# ==========================================================================


def handle_anime_denoise(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """逐张去除 GPT 生图的鱼鳞纹；原项目与模型保持不变，只调用其 CLI。"""
    return _run_per_material(ctx, params, _anime_denoise_one)


def _anime_denoise_one(
    ctx: TaskContext,
    params: dict[str, Any],
    material: Material,
    settings: SettingsService,
    materials: MaterialService,
    output_dir: str | None,
    index: int,
    total: int,
):
    """单张图片去噪：临时目录执行 → 拷贝结果 → 登记为图片素材。

    CLI 的 stdout 写到日志文件而不是管道，这样轮询循环可以持续调用
    ``ctx.check_control()``，取消任务时不必等 ffmpeg/torch 自己退出。
    """
    from app.services.anime_denoise_service import AnimeDenoiseService

    runtime = AnimeDenoiseService(ctx.db).resolve()
    if not runtime:
        raise tool_unavailable(["anime_denoise"])

    source = Path(material.file_path)
    if not source.exists():
        raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{material.title}")

    method = str(params.get("method") or "esrgan60_l0")
    all_methods = method == "all"
    work = Path(tempfile.mkdtemp(prefix="anime_denoise_", dir=str(settings.temp_dir())))
    log_path = work / "denoise.log"

    base = (index - 1) / total * 100
    span = 100 / total
    ctx.progress(base + 1)

    try:
        # 外部 CLI 对中文文件名/路径不敏感，统一用 ASCII 名跑，输出后再改回素材名。
        src_copy = work / ("input" + (source.suffix.lower() or ".png"))
        shutil.copy2(source, src_copy)
        temp_out = ensure_dir(work / "out")

        cmd = [
            runtime["python"], runtime["script"], str(src_copy),
            "--out", str(temp_out),
            "--l0", str(float(params.get("l0", 0.001))),
        ]
        cmd += ["--all"] if all_methods else ["--method", method]
        device = str(params.get("device") or "auto")
        if device != "auto":
            cmd += ["--device", device]

        env = AnimeDenoiseService(ctx.db).runtime_env(runtime)
        popen_kwargs: dict[str, Any] = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

        started = time.monotonic()
        deadline = started + 7200  # 单张 2 小时上限，防止大模型在 CPU 上无限跑
        offset = 0
        with log_path.open("wb") as log_file:
            proc = subprocess.Popen(
                cmd, cwd=runtime["home"], stdout=log_file, stderr=subprocess.STDOUT,
                env=env, **popen_kwargs,
            )
            try:
                while proc.poll() is None:
                    ctx.check_control()
                    time.sleep(0.4)
                    elapsed = time.monotonic() - started
                    if elapsed > deadline - started:
                        proc.kill()
                        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "去噪超过 2 小时，已自动终止")
                    with log_path.open("rb") as reader:
                        reader.seek(offset)
                        chunk = reader.read()
                        offset = reader.tell()
                    for line in chunk.decode("utf-8", "replace").splitlines():
                        if line.strip():
                            ctx.log(f"[去噪] {line[:300]}")
                    expected = temp_out / ("input_sheet.png" if all_methods else f"input_{method}.png")
                    phase = 0.9 if expected.exists() else min(0.85, elapsed / 90)
                    ctx.progress(base + span * phase)
            except TaskCanceledError:
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise

        if proc.returncode != 0:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-1200:]
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                f"去噪失败（exit {proc.returncode}）：{tail.strip() or '无错误输出'}",
            )

        primary_name = "input_sheet.png" if all_methods else f"input_{method}.png"
        primary = temp_out / primary_name
        if not primary.is_file():
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"去噪未生成结果文件：{primary_name}")

        out_dir = _out_dir_for(settings, material, output_dir)
        out_path = unique_path(out_dir / f"{material.title}_去噪{'对比' if all_methods else ''}.png")
        shutil.copy2(primary, out_path)

        if all_methods:
            # 候选图一并留在「去噪候选」子目录，方便用户对比后挑选。
            candidate_dir = ensure_dir(unique_path(out_dir / f"{material.title}_去噪候选"))
            for candidate in sorted(temp_out.glob("input_*.png")):
                shutil.copy2(candidate, candidate_dir / candidate.name.replace("input_", "", 1))

        size = out_path.stat().st_size
        mid = _register_output(
            ctx, materials, material, out_path,
            title_suffix="（去噪方案对比）" if all_methods else f"（去噪 {method}）",
            media_type=MediaType.IMAGE,
            add_to_library=params.get("add_to_library", True),
        )
        return ([mid] if mid else []), str(out_path), size
    finally:
        shutil.rmtree(work, ignore_errors=True)


def handle_crop_cover(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """封面裁剪：支持「视频素材抽帧」与「本地图片」两种输入。"""
    if params.get("material_id"):
        return _run_per_material(ctx, params, _crop_cover_one, single=True)
    if params.get("image_path"):
        return _crop_cover_from_file(ctx, params)
    raise validation_error("material_id 与 image_path 至少提供一个")


def _crop_cover_from_file(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """直接对本地图片裁剪（无素材库来源）。"""
    settings = SettingsService(ctx.db)
    materials = MaterialService(ctx.db)
    source = Path(str(params["image_path"]))
    if not source.exists():
        raise AppError(ErrorCode.INVALID_PATH, f"图片不存在：{source}")

    out_dir = ensure_dir(Path(params["output_dir"])) if params.get("output_dir") else ensure_dir(settings.tools_output_dir())
    fmt = params.get("format", "jpg")
    ratio = params.get("ratio", "16:9")
    out_path = unique_path(out_dir / f"{source.stem}_封面_{ratio.replace(':', 'x')}.{fmt}")

    ctx.progress(30)
    media_service.crop_image(
        source,
        out_path,
        ratio=ratio,
        width=params.get("width"),
        height=params.get("height"),
        mode=params.get("mode", "cover"),
        anchor=params.get("anchor", "center"),
        fmt=fmt,
    )
    size = out_path.stat().st_size if out_path.exists() else 0

    material_id = None
    if params.get("add_to_library", True):
        material = materials.create_material(
            file_path=out_path,
            title=f"{source.stem}_封面",
            platform=Platform.LOCAL,
            media_type=MediaType.IMAGE,
            tags=[],
            notes=f"封面裁剪（{ratio}）",
            probe=False,
            commit=True,
        )
        material_id = material.id
        ctx.link_material(material_id)

    ctx.progress(100)
    return {
        "material_ids": [material_id] if material_id else [],
        "output_paths": [str(out_path)],
        "file_size": size,
    }


def _run_per_material(
    ctx: TaskContext,
    params: dict[str, Any],
    func,
    *,
    single: bool = False,
) -> dict[str, Any]:
    """批量工具的公共驱动：逐条处理并累计进度。"""
    db = ctx.db
    materials = MaterialService(db)
    settings = SettingsService(db)

    ids = params.get("material_ids") or ([params["material_id"]] if params.get("material_id") else [])
    if not ids:
        raise validation_error("未指定要处理的素材")

    rows = list(db.scalars(select(Material).where(Material.id.in_(ids))).all())
    if not rows:
        raise AppError(ErrorCode.MATERIAL_NOT_FOUND, "素材不存在或已被删除")

    output_dir = params.get("output_dir")
    if output_dir:
        validate_target_dir(str(output_dir), create=True)

    total = len(rows)
    material_ids: list[int] = []
    output_paths: list[str] = []
    total_size = 0
    failed: list[dict[str, Any]] = []

    for index, material in enumerate(rows, start=1):
        ctx.check_control()
        try:
            created, out_path, size = func(ctx, params, material, settings, materials, output_dir, index, total)
        except AppError as exc:
            failed.append({"material_id": material.id, "message": exc.message})
            logger.warning("工具处理失败 material=%s：%s", material.id, exc.message)
            continue
        material_ids.extend(created)
        output_paths.append(out_path)
        total_size += size
        ctx.step(index, total, title=f"处理中（{index}/{total}）：{material.title}")

    if not material_ids and failed:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, failed[0]["message"])

    db.commit()
    result: dict[str, Any] = {
        "material_ids": material_ids,
        "output_paths": output_paths,
        "file_size": total_size,
    }
    if failed:
        result["failed"] = failed
    return result


def _out_dir_for(settings: SettingsService, material: Material, output_dir: str | None) -> Path:
    base = Path(output_dir) if output_dir else settings.tools_output_dir()
    return ensure_dir(base)


def _register_output(
    ctx: TaskContext,
    materials: MaterialService,
    source: Material,
    out_path: Path,
    *,
    title_suffix: str,
    media_type: str | None = None,
    category_slug: str = "output",
    add_to_library: bool = True,
    commit: bool = False,
) -> int | None:
    if not add_to_library:
        return None
    from app.db.models import Category

    category = ctx.db.scalars(select(Category).where(Category.slug == category_slug)).first()
    material = materials.create_material(
        file_path=out_path,
        title=f"{source.title}{title_suffix}"[:255],
        platform=source.platform,
        media_type=media_type or source.media_type,
        author=source.author,
        category_id=category.id if category else source.category_id,
        tags=[t.name for t in source.tags],
        notes=f"由「{source.title}」生成",
        quality=source.quality,
        source_url=source.source_url,
        source_id=source.source_id,
        probe=True,
        commit=commit,
    )
    return material.id


def _convert_one(ctx, params, material, settings, materials, output_dir, index, total):
    container = params["container"]
    out_dir = _out_dir_for(settings, material, output_dir)
    out_path = unique_path(out_dir / f"{material.title}_转换.{container}")
    duration = material.duration or 0

    args = media_service.build_convert_args(
        Path(material.file_path),
        out_path,
        container=container,
        video_codec=params.get("video_codec", "copy"),
        audio_codec=params.get("audio_codec", "aac"),
        crf=int(params.get("crf", 23)),
        preset=params.get("preset", "medium"),
        resolution=params.get("resolution"),
        audio_bitrate=params.get("audio_bitrate", "192k"),
        hardware_accel=bool(settings.get("tools.hardware_accel")),
    )

    base = (index - 1) / total * 100
    span = 100 / total
    media_service.run_ffmpeg(
        args,
        duration=duration,
        on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
        check_control=ctx.check_control,
        override=settings.ffmpeg_path(),
    )
    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（{container.upper()}）",
        add_to_library=params.get("add_to_library", True),
    )
    return ([mid] if mid else []), str(out_path), size


def _trim_one(ctx, params, material, settings, materials, output_dir, index, total):
    start = float(params["start"])
    end = float(params["end"])
    if end <= start:
        raise AppError(ErrorCode.INVALID_TIME_RANGE, f"截取区间无效：end（{end}）必须大于 start（{start}）")
    if material.duration and end > material.duration + 0.5:
        raise AppError(
            ErrorCode.INVALID_TIME_RANGE,
            f"截取区间无效：end（{end}）超出素材时长（{material.duration:.1f}s）",
        )

    out_dir = _out_dir_for(settings, material, output_dir)
    ext = params.get("output_format") or material.ext.lstrip(".") or "mp4"
    out_path = unique_path(out_dir / f"{material.title}_截取{start:.0f}-{end:.0f}.{ext}")

    precise = params.get("mode") == "precise" or params.get("reencode", False)
    args = media_service.build_trim_args(
        Path(material.file_path), out_path, start=start, end=end, precise=precise, container=params.get("output_format")
    )
    base = (index - 1) / total * 100
    span = 100 / total
    media_service.run_ffmpeg(
        args,
        duration=max(end - start, 1),
        on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
        check_control=ctx.check_control,
        override=settings.ffmpeg_path(),
    )
    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（截取 {start:.0f}-{end:.0f}s）",
        add_to_library=params.get("add_to_library", True),
    )
    return ([mid] if mid else []), str(out_path), size


def _extract_audio_one(ctx, params, material, settings, materials, output_dir, index, total):
    fmt = params.get("format", "mp3")
    out_dir = _out_dir_for(settings, material, output_dir)
    out_path = unique_path(out_dir / f"{material.title}_音频.{fmt}")
    args = media_service.build_audio_args(
        Path(material.file_path),
        out_path,
        fmt=fmt,
        bitrate=params.get("bitrate", "192k"),
        sample_rate=int(params.get("sample_rate", 44100)),
        channels=int(params.get("channels", 2)),
    )
    base = (index - 1) / total * 100
    span = 100 / total
    media_service.run_ffmpeg(
        args,
        duration=material.duration or 0,
        on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
        check_control=ctx.check_control,
        override=settings.ffmpeg_path(),
    )
    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（{fmt.upper()} 音频）",
        media_type=MediaType.AUDIO,
        category_slug="audio",
        add_to_library=params.get("add_to_library", True),
    )
    return ([mid] if mid else []), str(out_path), size


def _compress_one(ctx, params, material, settings, materials, output_dir, index, total):
    mode = params.get("mode", "crf")
    out_dir = _out_dir_for(settings, material, output_dir)
    out_path = unique_path(out_dir / f"{material.title}_压缩.mp4")
    duration = material.duration or 0

    target_bitrate = None
    pass_log = None
    if mode == "target_size":
        target_mb = params.get("target_size_mb")
        if not target_mb:
            raise validation_error("mode=target_size 时必须提供 target_size_mb")
        if not duration:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "无法获取素材时长，不能按目标体积压缩")
        target_bitrate = media_service.estimate_bitrate_for_size(duration, float(target_mb))
        pass_log = config.temp_path / f"ffmpeg-pass-{ctx.task.id}"

    base = (index - 1) / total * 100
    span = 100 / total

    def run_pass(pass_index: int | None, out_target: Path) -> None:
        args = media_service.build_compress_args(
            Path(material.file_path),
            out_target,
            mode=mode,
            crf=int(params.get("crf", 26)),
            target_bitrate=target_bitrate,
            preset=params.get("preset", "slow"),
            resolution=params.get("resolution"),
            max_bitrate=params.get("max_bitrate"),
            pass_log=pass_log,
            pass_index=pass_index,
        )
        media_service.run_ffmpeg(
            args,
            duration=duration,
            on_progress=lambda p: ctx.progress(min(base + p * span / 100, 99)),
            check_control=ctx.check_control,
            override=settings.ffmpeg_path(),
        )

    if mode == "target_size":
        # 两遍编码：第一遍只统计，输出丢弃到系统空设备
        run_pass(1, Path(os.devnull))
        run_pass(2, out_path)
        for leftover in config.temp_path.glob(f"ffmpeg-pass-{ctx.task.id}*"):
            try:
                leftover.unlink()
            except OSError:
                pass
    else:
        run_pass(None, out_path)

    size = out_path.stat().st_size if out_path.exists() else 0
    ratio = round(size / material.file_size, 3) if material.file_size else 0.0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（压缩 {human_size(size)}）",
        add_to_library=params.get("add_to_library", True),
    )
    ctx.progress(min(base + span, 99))
    return ([mid] if mid else []), str(out_path), size


def _crop_cover_one(ctx, params, material, settings, materials, output_dir, index, total):
    out_dir = _out_dir_for(settings, material, output_dir)
    fmt = params.get("format", "jpg")
    out_path = unique_path(out_dir / f"{material.title}_封面_{params.get('ratio', '16:9').replace(':', 'x')}.{fmt}")

    source_path = material.file_path
    temp_frame: Path | None = None
    if material.media_type == MediaType.VIDEO:
        temp_frame = config.temp_path / f"frame_{ctx.task.id}_{material.id}.jpg"
        if not media_service.extract_frame(
            material.file_path, temp_frame, float(params.get("timestamp", 0.0)), settings.ffmpeg_path()
        ):
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "视频抽帧失败，无法生成封面")
        source_path = str(temp_frame)

    try:
        media_service.crop_image(
            Path(source_path),
            out_path,
            ratio=params.get("ratio", "16:9"),
            width=params.get("width"),
            height=params.get("height"),
            mode=params.get("mode", "cover"),
            anchor=params.get("anchor", "center"),
            fmt=fmt,
        )
    finally:
        if temp_frame and temp_frame.exists():
            try:
                temp_frame.unlink()
            except OSError:
                pass

    size = out_path.stat().st_size if out_path.exists() else 0
    mid = _register_output(
        ctx, materials, material, out_path,
        title_suffix=f"（封面 {params.get('ratio', '16:9')}）",
        media_type=MediaType.IMAGE,
        category_slug="cover",
        add_to_library=params.get("add_to_library", True),
    )
    ctx.progress(100)
    return ([mid] if mid else []), str(out_path), size


def handle_subtitle(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """字幕提取：ffmpeg 抽音频 + faster-whisper 识别。"""
    db = ctx.db
    materials = MaterialService(db)
    settings = SettingsService(db)

    material = materials.get(int(params["material_id"]))
    src = Path(material.file_path)
    if not src.exists():
        raise AppError(ErrorCode.FILE_MISSING, f"素材文件已丢失：{src}")

    # 模型来源必须**在导入 faster_whisper / huggingface_hub 之前**确定：
    # huggingface_hub 在导入时就把 HF_ENDPOINT 读进模块常量，之后再设置环境变量不生效。
    model_size = str(params.get("model") or settings.get("tools.subtitle_model") or "base")
    local_dir = settings.get("tools.subtitle_model_dir")
    hf_endpoint = settings.get("tools.hf_endpoint")
    if hf_endpoint:
        os.environ["HF_ENDPOINT"] = str(hf_endpoint)
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", str(config.hf_download_timeout))
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "10")

    try:
        from faster_whisper import WhisperModel  # type: ignore
    except ImportError as exc:
        raise tool_unavailable(["faster-whisper"]) from exc

    ffmpeg = settings.ffmpeg_path()
    if not ffmpeg:
        raise tool_unavailable(["ffmpeg"])

    # 1) 抽取 16k 单声道 wav
    audio_path = config.temp_path / f"subtitle_{ctx.task.id}.wav"
    ctx.progress(2, title="正在提取音轨")
    media_service.run_ffmpeg(
        ["-i", str(src), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", "-y", str(audio_path)],
        duration=material.duration or 0,
        on_progress=lambda p: ctx.progress(min(2 + p * 0.13, 15)),
        check_control=ctx.check_control,
        override=ffmpeg,
    )

    # 2) 识别
    ctx.progress(16, title=f"正在识别语音（模型 {model_size}）")
    model_cache = ensure_dir(config.cache_path / "whisper")
    # 配置了本地模型目录时直接指向它，完全不联网
    model_ref = str(local_dir) if local_dir and Path(str(local_dir)).is_dir() else model_size

    try:
        model = WhisperModel(
            model_ref,
            device="auto",
            compute_type="int8",
            download_root=str(model_cache),
        )
        segments, info = model.transcribe(
            str(audio_path),
            language=params.get("language", "zh"),
            vad_filter=True,
            beam_size=5,
        )
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if any(k in msg for k in ("10061", "ConnectError", "Connection", "timed out", "Timeout", "MaxRetry")):
            # 模型无法获取属于「依赖不可用」而非「媒体处理失败」，用 50001 让前端给出配置引导
            raise AppError(
                ErrorCode.TOOL_UNAVAILABLE,
                f"语音识别模型「{model_size}」不可用：无法访问模型源（{hf_endpoint or 'huggingface.co'}）。"
                "请在「设置 → 创作工具」配置本地模型目录（tools.subtitle_model_dir），或检查网络后重试。",
            ) from exc
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"语音识别失败：{exc}") from exc

    collected: list[tuple[float, float, str]] = []
    duration = material.duration or 1.0
    for seg in segments:
        ctx.check_control()
        collected.append((seg.start, seg.end, (seg.text or "").strip()))
        ctx.progress(min(16 + seg.end / max(duration, 1) * 78, 94))

    if audio_path.exists():
        try:
            audio_path.unlink()
        except OSError:
            pass

    # 3) 落盘
    out_dir = ensure_dir(Path(params["output_dir"])) if params.get("output_dir") else ensure_dir(settings.tools_output_dir())
    fmt = params.get("format", "srt")
    out_path = unique_path(out_dir / f"{material.title}_字幕.{fmt}")
    _write_subtitle(out_path, collected, fmt)

    ctx.progress(100)
    return {
        "material_ids": [],
        "output_paths": [str(out_path)],
        "file_size": out_path.stat().st_size if out_path.exists() else 0,
        "subtitle_path": str(out_path),
        "language": params.get("language", "zh"),
        "segments": len(collected),
        "text_preview": (collected[0][2][:80] if collected else ""),
    }


def _write_subtitle(path: Path, segments: list[tuple[float, float, str]], fmt: str) -> None:
    def ts(seconds: float, vtt: bool = False) -> str:
        ms = int(round(seconds * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        sep = "." if vtt else ","
        return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"

    if fmt == "txt":
        path.write_text("\n".join(seg[2] for seg in segments), encoding="utf-8")
        return
    if fmt == "vtt":
        lines = ["WEBVTT", ""]
        for start, end, text in segments:
            lines += [f"{ts(start, True)} --> {ts(end, True)}", text, ""]
    else:
        lines = []
        for i, (start, end, text) in enumerate(segments, start=1):
            lines += [str(i), f"{ts(start)} --> {ts(end)}", text, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


# ==========================================================================
# 备份
# ==========================================================================


def handle_backup(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    db = ctx.db
    backup: Backup | None = db.get(Backup, ctx.task.ref_id) if ctx.task.ref_id else None
    materials = MaterialService(db)

    scope = params.get("scope", "all")
    fmt = params.get("format", "zip")

    stmt = select(Material).where(Material.file_path != "")
    if scope == "categories":
        ids: list[int] = []
        for cid in params.get("category_ids") or []:
            ids.extend(materials._category_descendants(int(cid)))
        stmt = stmt.where(Material.category_id.in_(ids))
    elif scope == "materials":
        stmt = stmt.where(Material.id.in_(params.get("material_ids") or []))

    rows = list(db.scalars(stmt).all())
    files = [(Path(m.file_path), m) for m in rows if Path(m.file_path).exists()]
    total_size = sum(p.stat().st_size for p, _ in files)

    target_dir = validate_target_dir(str(params.get("target_path")), create=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if backup is not None:
        backup.status = TaskStatus.RUNNING
        db.flush()

    if fmt == "copy":
        dest_root = unique_path(target_dir / f"worktable_{stamp}")
        ensure_dir(dest_root)
        for index, (src, material) in enumerate(files, start=1):
            ctx.check_control()
            rel_dir = material.category.name if material.category else "未分类"
            dest = unique_path(dest_root / rel_dir / src.name)
            ensure_dir(dest.parent)
            shutil.copy2(src, dest)
            ctx.step(index, len(files), title=f"备份中（{index}/{len(files)}）：{src.name}")
        target_path = dest_root
        compressed_size = total_size
    else:
        zip_path = unique_path(target_dir / f"worktable_{stamp}.zip")
        level = int(params.get("compress_level", 6))
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=max(0, min(level, 9))) as zf:
            for index, (src, material) in enumerate(files, start=1):
                ctx.check_control()
                rel_dir = material.category.name if material.category else "未分类"
                zf.write(src, arcname=f"{rel_dir}/{src.name}")
                ctx.step(index, len(files), title=f"打包中（{index}/{len(files)}）：{src.name}")
            if params.get("include_meta", True):
                meta = [materials.serialize(m) for m in rows]
                zf.writestr("metadata.json", json.dumps(meta, ensure_ascii=False, indent=2))
        target_path = zip_path
        compressed_size = zip_path.stat().st_size if zip_path.exists() else 0

    if backup is not None:
        backup.status = TaskStatus.SUCCESS
        backup.target_path = str(target_path)
        backup.file_count = len(files)
        backup.total_size = total_size
        backup.compressed_size = compressed_size
        backup.finished_at = datetime.now()
        db.commit()

    ctx.progress(100)
    return {
        "backup_id": backup.id if backup else None,
        "target_path": str(target_path),
        "file_count": len(files),
        "total_size": total_size,
        "compressed_size": compressed_size,
        "output_paths": [str(target_path)],
        "material_ids": [],
        "file_size": compressed_size,
    }


# ==========================================================================
# 查重扫描
# ==========================================================================


def handle_dedup_scan(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    db = ctx.db
    ctx.progress(30, title="正在比对素材指纹")
    summary = DedupService(db).scan_summary()
    ctx.progress(100)
    return {
        "group_count": summary["group_count"],
        "duplicate_count": summary["duplicate_count"],
        "wasted_bytes": summary["wasted_bytes"],
        "material_ids": [],
        "output_paths": [],
    }


# ==========================================================================
# AI 智能成片（Agent）
# ==========================================================================


def handle_agent_video(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """自然语言 → 剧本 → 分镜 → 配图 → Remotion 渲染成片。

    模型调用与渲染都在本线程内同步执行；每一步的中间产物落盘到
    `data/agent/runs/<task_id>/`，可通过 `GET /agent/runs/{id}` 回看。
    """
    from app.services.agent.image_gen import ImageClient
    from app.services.agent.llm import LLMClient
    from app.services.agent.pipeline import AgentPipeline, AgentRun
    from app.services.agent.remotion import RemotionRenderer
    from app.services.agent.settings import AgentSettings

    settings = SettingsService(ctx.db)
    agent_settings = AgentSettings(settings)
    materials = MaterialService(ctx.db)

    task_id = ctx.task.id
    prompt = str(params.get("prompt") or "")
    work_dir = agent_settings.work_root() / task_id

    llm = LLMClient(agent_settings.llm())

    # 图片模型不可用时降级为纯文字排版，而不是整单失败
    image_client = None
    with_images = bool(params.get("with_images", True))
    if with_images:
        try:
            image_client = ImageClient(agent_settings.image())
        except AppError as exc:
            logger.warning("[%s] 图片模型不可用，降级为纯文字排版：%s", task_id, exc.message)
            with_images = False

    run = AgentRun(
        task_id=task_id,
        prompt=prompt,
        duration=float(params.get("duration") or 30),
        aspect=str(params.get("aspect") or "16:9"),
        style=params.get("style"),
        work_dir=work_dir,
    )

    def _on_progress(pct: float, message: str) -> None:
        logger.info("[%s] %.0f%% %s", task_id, pct, message)
        ctx.progress(min(pct, 70))

    pipeline = AgentPipeline(
        llm=llm,
        image=image_client,
        run=run,
        on_progress=_on_progress,
        check_control=ctx.check_control,
        with_images=with_images,
    )
    pipeline.run()
    ctx.check_control()

    # ---- 渲染 ----
    ctx.progress(72)
    out_path = work_dir / "output.mp4"
    renderer = RemotionRenderer(agent_settings)
    renderer.render(
        task_id=task_id,
        props=run.props,
        images=run.images,
        out_file=out_path,
        on_progress=lambda p: ctx.progress(min(72 + p * 0.26, 98)),
        check_control=ctx.check_control,
    )

    # ---- 入库 ----
    material_ids: list[int] = []
    if params.get("add_to_library", True) and out_path.exists():
        from app.db.models import Category

        category = ctx.db.scalars(select(Category).where(Category.slug == "output")).first()
        title = str(params.get("title") or run.script.get("title") or prompt[:20])[:200]
        material = materials.create_material(
            file_path=out_path,
            title=title,
            platform=Platform.LOCAL,
            media_type=MediaType.VIDEO,
            author="AI 创作",
            category_id=category.id if category else None,
            tags=["AI成片"],
            notes=f"由 AI 智能成片生成｜{run.script.get('logline') or prompt[:60]}",
            quality=QualityCode.ORIGINAL,
            probe=True,
            commit=False,
        )
        material_ids.append(material.id)

    ctx.progress(100)
    return {
        "material_ids": material_ids,
        "output_paths": [str(out_path)],
        "file_size": out_path.stat().st_size if out_path.exists() else 0,
        "script": run.script,
        "storyboard": run.storyboard,
        "with_images": with_images,
    }


def handle_agent_edit(ctx: TaskContext, params: dict[str, Any]) -> dict[str, Any]:
    """用户素材 + 文案 + 剪辑要求 → 剪辑决策表 → ffmpeg 合成。

    与 `handle_agent_video` 的关键差异：不生成任何画面，也不依赖 Remotion/Node。
    素材已经是用户拍好的画面，模型只决定怎么切。所以这条链路在只装了 ffmpeg
    的机器上就能跑，也快得多（转码 vs 逐帧渲染）。
    """
    from app.services.agent.compose import ComposeSpec, compose
    from app.services.agent.editing import (
        EditSource,
        build_edit_prompt,
        normalize_plan,
        plan_to_json,
    )
    from app.services.agent.llm import LLMClient
    from app.services.agent.pipeline import ASPECT_SIZES
    from app.services.agent.settings import AgentSettings

    settings = SettingsService(ctx.db)
    agent_settings = AgentSettings(settings)
    material_service = MaterialService(ctx.db)

    task_id = ctx.task.id
    ids = [int(x) for x in (params.get("material_ids") or [])]
    rows = ctx.db.scalars(select(Material).where(Material.id.in_(ids))).all()
    by_id = {m.id: m for m in rows}
    ordered = [by_id[i] for i in ids if i in by_id]
    if not ordered:
        raise AppError(ErrorCode.VALIDATION_ERROR, "所选素材已被删除，无法剪辑")

    work_dir = agent_settings.work_root() / task_id
    work_dir.mkdir(parents=True, exist_ok=True)

    # 真实时长是剪辑的基准：库里没探到就现场 ffprobe，并把结果补回库避免重复探测
    sources = []
    for m in ordered:
        duration = float(m.duration or 0)
        width, height = m.width, m.height
        if duration <= 0 or not width or not height:
            info = media_service.probe(m.file_path)
            duration = duration or float(info.get("duration") or 0)
            width = width or info.get("width")
            height = height or info.get("height")
            if duration <= 0:
                raise AppError(
                    ErrorCode.MEDIA_PROCESS_FAILED,
                    f"「{m.title}」无法读取时长，文件可能已损坏",
                )
            m.duration, m.width, m.height = duration, width, height
        sources.append(
            EditSource(
                material_id=m.id,
                title=m.title,
                duration=duration,
                path=m.file_path,
                width=width,
                height=height,
                # 素材备注往往就是用户写的画面说明，正好喂给模型做匹配
                note=(m.notes or "")[:120],
            )
        )

    ctx.progress(5)
    llm = LLMClient(agent_settings.llm())
    system, user = build_edit_prompt(
        sources=sources,
        copy_text=str(params.get("copy_text") or ""),
        style_request=str(params.get("request") or ""),
        target_duration=params.get("target_duration"),
        keep_audio=bool(params.get("keep_audio", False)),
    )
    data = llm.complete_json(system, user)
    ctx.progress(28)
    ctx.check_control()

    plan = normalize_plan(data, sources=sources, target_duration=params.get("target_duration"))
    (work_dir / "edit_plan.json").write_text(plan_to_json(plan), encoding="utf-8")
    logger.info(
        "[%s] 剪辑方案：%d 段 / 预计 %.1fs（%d 个素材）",
        task_id,
        len(plan.clips),
        plan.duration,
        len(sources),
    )

    aspect = str(params.get("aspect") or "16:9")
    width, height = ASPECT_SIZES.get(aspect, (1920, 1080))
    out_path = work_dir / "output.mp4"
    compose(
        plan,
        out_file=out_path,
        work_dir=work_dir / "compose",
        spec=ComposeSpec(width=width, height=height, fps=30),
        on_progress=lambda p: ctx.progress(min(30 + p * 0.68, 98)),
        check_control=ctx.check_control,
    )

    # ---- 入库 ----
    material_ids: list[int] = []
    if params.get("add_to_library", True) and out_path.exists():
        from app.db.models import Category

        category = ctx.db.scalars(select(Category).where(Category.slug == "output")).first()
        title = str(params.get("title") or plan.title or f"{len(sources)} 段素材剪辑")[:200]
        material = material_service.create_material(
            file_path=out_path,
            title=title,
            platform=Platform.LOCAL,
            media_type=MediaType.VIDEO,
            author="AI 创作",
            category_id=category.id if category else None,
            tags=["AI剪辑"],
            notes=f"由 AI 自动剪辑生成｜{plan.logline or '素材拼接'}",
            quality=QualityCode.ORIGINAL,
            probe=True,
            commit=False,
        )
        material_ids.append(material.id)

    ctx.progress(100)
    return {
        "material_ids": material_ids,
        "output_paths": [str(out_path)],
        "file_size": out_path.stat().st_size if out_path.exists() else 0,
        "plan": plan.to_dict(),
        "clip_count": len(plan.clips),
        "duration": plan.duration,
    }


# ==========================================================================
# 注册表
# ==========================================================================

HANDLERS: dict[str, Any] = {
    "download": handle_download,
    "import": handle_import,
    "convert": handle_convert,
    "trim": handle_trim,
    "extract_audio": handle_extract_audio,
    "compress": handle_compress,
    "subtitle": handle_subtitle,
    "crop_cover": handle_crop_cover,
    "upscale": handle_upscale,
    "interpolate": handle_interpolate,
    "anime_denoise": handle_anime_denoise,
    "agent_video": handle_agent_video,
    "agent_edit": handle_agent_edit,
    "backup": handle_backup,
    "dedup_scan": handle_dedup_scan,
}
