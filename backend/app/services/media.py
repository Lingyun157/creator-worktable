"""媒体处理底层：ffmpeg / ffprobe / Pillow 封装。

所有能力在依赖缺失时抛 TOOL_UNAVAILABLE，由上层路由转换为标准错误码。
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.config import config
from app.core.constants import ErrorCode
from app.core.errors import AppError, tool_unavailable

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float], None]


# --------------------------------------------------------------------------
# 依赖探测
# --------------------------------------------------------------------------


def ffmpeg_path(override: str | None = None) -> str | None:
    if override and Path(override).exists():
        return override
    return config.resolve_ffmpeg()


def ffprobe_path(override: str | None = None) -> str | None:
    if override:
        probe = Path(override).with_name("ffprobe" + (".exe" if Path(override).suffix == ".exe" else ""))
        if probe.exists():
            return str(probe)
    return config.resolve_ffprobe()


def ffmpeg_available(override: str | None = None) -> bool:
    return ffmpeg_path(override) is not None


def ffmpeg_version(override: str | None = None) -> str | None:
    exe = ffmpeg_path(override)
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-version"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=10, check=False,
        )
        if proc.returncode == 0 and proc.stdout:
            first = proc.stdout.splitlines()[0]
            m = re.search(r"version\s+(\S+)", first)
            return m.group(1) if m else first[:40]
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def require_ffmpeg(override: str | None = None) -> str:
    exe = ffmpeg_path(override)
    if not exe:
        raise tool_unavailable(["ffmpeg"])
    return exe


# --------------------------------------------------------------------------
# 元数据探测
# --------------------------------------------------------------------------


def probe(path: str | Path, override: str | None = None) -> dict[str, Any]:
    """读取媒体元数据，失败返回空 dict（不抛异常，便于容错入库）。"""
    probe_exe = ffprobe_path(override)
    p = Path(path)
    if not probe_exe or not p.exists():
        return {}
    cmd = [
        probe_exe,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(p),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False)
        if proc.returncode != 0:
            return {}
        raw = json.loads(proc.stdout or "{}")
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return {}

    fmt = raw.get("format") or {}
    streams = raw.get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = _to_float(fmt.get("duration"))
    if duration is None and video:
        duration = _to_float(video.get("duration"))

    width = height = None
    if video and video.get("width"):
        width = int(video["width"])
        height = int(video["height"])
        # 处理旋转元数据
        rotation = None
        for sd in video.get("side_data_list") or []:
            if "rotation" in sd:
                rotation = abs(int(sd["rotation"])) % 180
        if rotation == 90:
            width, height = height, width

    return {
        "duration": duration,
        "width": width,
        "height": height,
        "fps": parse_fps(video.get("r_frame_rate")) if video else None,
        "video_codec": video.get("codec_name") if video else None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "bit_rate": _to_int(fmt.get("bit_rate")),
        "size": _to_int(fmt.get("size")),
        "has_video": video is not None,
        "has_audio": audio is not None,
    }


def _to_float(value: Any) -> float | None:
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _to_int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def extract_frame(video: str | Path, target: str | Path, timestamp: float = 0.0, override: str | None = None) -> bool:
    """抽取视频帧作为封面。"""
    exe = ffmpeg_path(override)
    if not exe:
        return False
    Path(target).parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        exe, "-y", "-v", "error",
        "-ss", f"{max(timestamp, 0):.3f}",
        "-i", str(video),
        "-frames:v", "1",
        "-q:v", "3",
        str(target),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60, check=False,
        )
        return proc.returncode == 0 and Path(target).exists()
    except (OSError, subprocess.SubprocessError):
        return False


def make_thumbnail(
    source: str | Path,
    target: str | Path,
    width: int = 320,
    height: int = 180,
    override: str | None = None,
    media_type: str = "video",
) -> bool:
    """生成缩略图。视频走抽帧 + 缩放，图片走 Pillow 缩放。"""
    src = Path(source)
    if not src.exists():
        return False
    dst = Path(target)
    dst.parent.mkdir(parents=True, exist_ok=True)

    if media_type == "image":
        try:
            from PIL import Image

            with Image.open(src) as img:
                img = img.convert("RGB")
                img.thumbnail((width, height))
                img.save(dst, "JPEG", quality=85)
            return True
        except Exception as exc:  # noqa: BLE001 - Pillow 缺失或图片损坏
            logger.debug("Pillow 缩略图失败：%s", exc)
            return False

    exe = ffmpeg_path(override)
    if not exe:
        return False
    cmd = [
        exe, "-y", "-v", "error",
        "-ss", "0.5",
        "-i", str(src),
        "-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black",
        "-frames:v", "1",
        "-q:v", "4",
        str(dst),
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=90, check=False,
        )
        return proc.returncode == 0 and dst.exists()
    except (OSError, subprocess.SubprocessError):
        return False


# --------------------------------------------------------------------------
# 素材缩略图缓存
# --------------------------------------------------------------------------

#: 静态图片后缀：cover_path 命中这些时必须按 image 走 Pillow 缩放
_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def thumbnail_cache_file(material: Any, width: int, height: int) -> Path:
    """缩略图缓存路径：绑定素材内容标识，而不只是 id + 尺寸。

    素材删除后 SQLite 会复用自增 id，旧的 ``mat_{id}_{w}x{h}.jpg`` 只判断
    "文件在不在"，新素材会直接命中上一批素材残留的缩略图（表现为几个不相干
    的视频共用一张封面、卡片与详情尺寸不同时对不上）。这里把源文件路径、
    大小、修改时间以及远程封面 URL 一起纳入指纹：源文件一变指纹就变，缓存
    自动失效，永远不会跨素材串图。
    """
    parts = [
        str(material.id),
        material.file_path or "",
        material.cover_path or "",
        material.cover_url or "",
    ]
    for raw in (material.file_path, material.cover_path):
        if raw:
            try:
                st = Path(raw).stat()
                parts.append(f"{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                parts.append("missing")
    digest = hashlib.sha256("|".join(parts).encode("utf-8", "replace")).hexdigest()[:16]
    return config.thumbnail_path / f"mat_{material.id}_{digest}_{width}x{height}.jpg"


def thumbnail_source(material: Any) -> tuple[Path, str]:
    """返回 (缩略图源文件, 媒体类型)。

    ``cover_path`` 是下载完成时抽帧得到的一张静态图；旧实现仍按素材本身的
    media_type=video 送进 ffmpeg 做 ``-ss 0.5`` 抽帧，对一张 jpg 语义不稳。
    命中图片后缀时改走 Pillow 缩放。
    """
    cover = material.cover_path
    if cover and Path(cover).suffix.lower() in _IMAGE_SUFFIXES and Path(cover).exists():
        return Path(cover), "image"
    return Path(material.file_path), material.media_type


def purge_thumbnail_cache(material_id: int) -> None:
    """删除该素材的全部缩略图缓存（含所有尺寸与历史指纹版本）。"""
    for path in config.thumbnail_path.glob(f"mat_{material_id}_*.jpg"):
        try:
            path.unlink()
        except OSError:
            logger.debug("删除缩略图缓存失败：%s", path, exc_info=True)


# --------------------------------------------------------------------------
# 转码执行
# --------------------------------------------------------------------------


def run_ffmpeg(
    args: list[str],
    *,
    duration: float | None = None,
    on_progress: ProgressCallback | None = None,
    check_control: Callable[[], None] | None = None,
    override: str | None = None,
    timeout: int = 3600,
) -> str:
    """执行 ffmpeg，按 `-progress` 输出回调进度；返回 stderr 摘要（失败时抛出）。"""
    exe = require_ffmpeg(override)
    cmd = [exe, "-y", "-hide_banner", "-nostdin", "-progress", "pipe:1", "-nostats", *args]

    logger.debug("执行 ffmpeg：%s", " ".join(cmd[:12]) + " ...")
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except OSError as exc:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"无法启动 ffmpeg：{exc}") from exc

    assert proc.stdout is not None

    # 关键：必须并发抽干 stderr。Windows 匿名管道缓冲区只有 4KB 左右，
    # 若只读 stdout，ffmpeg 写满 stderr 后会阻塞，`for line in proc.stdout`
    # 将永远等不到 EOF（表现为工具任务长时间卡在 running）。
    stderr_chunks: list[str] = []

    def _drain_stderr() -> None:
        try:
            assert proc.stderr is not None
            for chunk in iter(lambda: proc.stderr.read(4096), ""):
                stderr_chunks.append(chunk)
        except (ValueError, OSError):  # 进程被 kill 后管道关闭属正常
            pass

    reader = threading.Thread(target=_drain_stderr, name="ffmpeg-stderr", daemon=True)
    reader.start()

    try:
        for line in proc.stdout:
            if check_control is not None:
                check_control()
            line = line.strip()
            if not line or "=" not in line:
                continue
            key, _, value = line.partition("=")
            if key == "out_time_ms" and on_progress and duration:
                try:
                    seconds = int(value) / 1_000_000
                except ValueError:
                    continue
                on_progress(min(seconds / duration * 100, 99.0))
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "媒体处理超时") from None
    finally:
        if proc.poll() is None:
            proc.kill()
        reader.join(timeout=5)

    stderr = "".join(stderr_chunks)
    if proc.returncode != 0:
        tail = "\n".join(stderr.strip().splitlines()[-5:])
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"媒体处理失败：{tail or '未知错误'}", detail=tail)

    if on_progress:
        on_progress(100.0)
    return stderr


# --------------------------------------------------------------------------
# 参数构造
# --------------------------------------------------------------------------

VIDEO_CODECS = {"h264": "libx264", "h265": "libx265", "vp9": "libvpx-vp9"}
AUDIO_CODECS = {"aac": "aac", "mp3": "libmp3lame", "opus": "libopus"}

RESOLUTION_PRESETS = {
    "4k": "3840:2160",
    "2160p": "3840:2160",
    "1080p": "1920:1080",
    "720p": "1280:720",
    "480p": "854:480",
    "360p": "640:360",
}


def normalize_resolution(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip().lower()
    if v in RESOLUTION_PRESETS:
        return RESOLUTION_PRESETS[v]
    if re.fullmatch(r"\d{3,5}x\d{3,5}", v):
        return v.replace("x", ":")
    raise AppError(ErrorCode.VALIDATION_ERROR, f"分辨率格式无效：{value}")


def build_scale_filter(resolution: str | None) -> list[str]:
    norm = normalize_resolution(resolution)
    if not norm:
        return []
    w, h = norm.split(":")
    # 保持宽高比缩放，宽高取偶数避免编码报错
    return ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,scale=trunc(iw/2)*2:trunc(ih/2)*2"]


def build_convert_args(
    src: Path,
    dst: Path,
    *,
    container: str,
    video_codec: str = "copy",
    audio_codec: str = "aac",
    crf: int = 23,
    preset: str = "medium",
    resolution: str | None = None,
    audio_bitrate: str = "192k",
    hardware_accel: bool = False,
) -> list[str]:
    args: list[str] = ["-i", str(src)]
    is_audio_only = container in {"mp3", "wav", "m4a", "aac", "flac"}

    if is_audio_only:
        args += ["-vn"]
        codec = {"mp3": "libmp3lame", "m4a": "aac", "aac": "aac", "flac": "flac", "wav": "pcm_s16le"}[container]
        args += ["-c:a", codec]
        if container not in {"wav", "flac"}:
            args += ["-b:a", audio_bitrate]
    else:
        if video_codec == "copy":
            args += ["-c:v", "copy"]
        else:
            codec = VIDEO_CODECS.get(video_codec, "libx264")
            args += ["-c:v", codec, "-crf", str(crf), "-preset", preset]
            if hardware_accel and codec == "libx264":
                args = args[:-4] + ["-c:v", "h264_nvenc", "-cq", str(crf), "-preset", "p4"]
        if audio_codec == "copy":
            args += ["-c:a", "copy"]
        else:
            args += ["-c:a", AUDIO_CODECS.get(audio_codec, "aac"), "-b:a", audio_bitrate]
        args += build_scale_filter(resolution)
        args += ["-movflags", "+faststart"]

    args += ["-y", str(dst)]
    return args


def build_trim_args(
    src: Path,
    dst: Path,
    *,
    start: float,
    end: float,
    precise: bool = False,
    container: str | None = None,
) -> list[str]:
    duration = max(end - start, 0.01)
    if precise:
        # 精确截取：-ss 放输出侧，重编码
        args = [
            "-i", str(src),
            "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
            "-c:v", "libx264", "-crf", "18", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "192k",
            "-avoid_negative_ts", "make_zero",
        ]
    else:
        # 快速截取：-ss 放输入侧，流拷贝（关键帧对齐）
        args = [
            "-ss", f"{start:.3f}",
            "-i", str(src),
            "-t", f"{duration:.3f}",
            "-c", "copy",
            "-avoid_negative_ts", "make_zero",
        ]
    if container and container != src.suffix.lstrip("."):
        args += ["-f", container]
    args += [str(dst)]
    return args


def build_audio_args(
    src: Path,
    dst: Path,
    *,
    fmt: str = "mp3",
    bitrate: str = "192k",
    sample_rate: int = 44100,
    channels: int = 2,
) -> list[str]:
    codec = {"mp3": "libmp3lame", "wav": "pcm_s16le", "aac": "aac", "m4a": "aac", "flac": "flac"}.get(fmt, "libmp3lame")
    args = ["-i", str(src), "-vn", "-c:a", codec, "-ar", str(sample_rate), "-ac", str(channels)]
    if fmt not in {"wav", "flac"}:
        args += ["-b:a", bitrate]
    args += ["-y", str(dst)]
    return args


def build_compress_args(
    src: Path,
    dst: Path,
    *,
    mode: str = "crf",
    crf: int = 26,
    target_bitrate: str | None = None,
    preset: str = "slow",
    resolution: str | None = None,
    max_bitrate: str | None = None,
    pass_log: Path | None = None,
    pass_index: int | None = None,
) -> list[str]:
    args: list[str] = []
    if pass_index:
        args += ["-pass", str(pass_index), "-passlogfile", str(pass_log)]
    args += ["-i", str(src), "-c:v", "libx264", "-preset", preset]
    if mode == "target_size" and target_bitrate:
        args += ["-b:v", target_bitrate]
        if max_bitrate:
            args += ["-maxrate", max_bitrate, "-bufsize", max_bitrate.replace("M", "M").replace("k", "k")]
    else:
        args += ["-crf", str(crf)]
    args += ["-c:a", "aac", "-b:a", "128k"]
    args += build_scale_filter(resolution)
    args += ["-movflags", "+faststart", "-y", str(dst)]
    return args


def estimate_bitrate_for_size(duration: float, target_mb: float, audio_kbps: int = 128) -> str:
    """按目标体积反推视频码率（kbps）。"""
    if duration <= 0:
        return "2M"
    total_kbits = target_mb * 8192
    video_kbits = max(total_kbits - audio_kbps * duration, total_kbits * 0.5)
    kbps = max(int(video_kbits / duration), 200)
    return f"{kbps}k"


# --------------------------------------------------------------------------
# 画质增强：超分辨率 / 补帧（ffmpeg 通道）
# --------------------------------------------------------------------------


def parse_fps(value: Any) -> float | None:
    """解析 ffprobe 的 `r_frame_rate`（如 `30000/1001`）。"""
    if value is None:
        return None
    text = str(value)
    try:
        if "/" in text:
            num, _, den = text.partition("/")
            denominator = float(den)
            if denominator == 0:
                return None
            fps = float(num) / denominator
        else:
            fps = float(text)
    except (TypeError, ValueError):
        return None
    if fps <= 0 or fps > 1000:
        return None
    return round(fps, 3)


def build_upscale_filter(
    *,
    scale: float = 2.0,
    target_width: int | None = None,
    target_height: int | None = None,
    sharpen: bool = True,
) -> str:
    """构造超分滤镜链。

    指定 `target_width/target_height` 时按目标分辨率缩放，否则按 `scale` 倍放大。
    宽高统一取偶数（H.264/H.265 要求），`flags=lanczos` 保证放大质量。
    """
    if target_width and target_height:
        chain = f"scale={int(target_width)}:{int(target_height)}:flags=lanczos"
    else:
        factor = max(float(scale), 1.0)
        # trunc(.../2)*2 保证输出宽高为偶数
        chain = f"scale=trunc(iw*{factor}/2)*2:trunc(ih*{factor}/2)*2:flags=lanczos"
    if sharpen:
        chain += ",unsharp=5:5:1.0:5:5:0.0"
    return chain


def build_upscale_args(
    src: Path,
    dst: Path,
    *,
    scale: float = 2.0,
    target_width: int | None = None,
    target_height: int | None = None,
    sharpen: bool = True,
    crf: int = 18,
    preset: str = "medium",
    audio_copy: bool = True,
) -> list[str]:
    """超分辨率（视频放大）ffmpeg 参数。"""
    args = ["-i", str(src), "-vf", build_upscale_filter(
        scale=scale, target_width=target_width, target_height=target_height, sharpen=sharpen
    )]
    args += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
    args += ["-c:a", "copy"] if audio_copy else ["-c:a", "aac", "-b:a", "192k"]
    args += ["-movflags", "+faststart", "-y", str(dst)]
    return args


def build_interpolate_filter(
    target_fps: float,
    *,
    mi_mode: str = "mci",
    mc_mode: str = "obmc",
    me_mode: str = "bilat",
    vsbmc: bool = False,
    search_param: int | None = 16,
) -> str:
    """构造补帧滤镜。

    ## 为什么默认参数不是「最高质量那一套」

    `minterpolate` 是逐帧做运动估计，开销极大。实测 1080P30→60（2 秒素材）：
    - `mci + aobmc + bidir + vsbmc=1`（业界常抄的「最高质量」组合）**39.3s**，约 20 倍实时；
      一条 1 分钟视频要跑 20 分钟，用户会以为卡死。
    - `mci + obmc + bilat + vsbmc=0 + search_param=16` **19.4s**，速度翻倍，肉眼差异极小。
    - `mi_mode=dup` 只是复制帧，用 `fps` 滤镜即可（0.9s，快 40 倍）。
    - `mi_mode=blend` 帧混合约 1s（可能有重影），适合急用。

    因此默认走「均衡」档，最高质量仍可通过参数显式指定。
    """
    fps = max(float(target_fps), 1.0)
    fps_text = str(int(fps)) if float(fps).is_integer() else f"{fps:g}"

    # dup 只是复制帧以对齐帧率，用 minterpolate 纯属浪费，直接用 fps 滤镜
    if mi_mode == "dup":
        return f"fps={fps_text}"

    parts = [f"fps={fps_text}", f"mi_mode={mi_mode}"]
    if mi_mode == "mci":
        parts += [f"mc_mode={mc_mode}", f"me_mode={me_mode}", f"vsbmc={1 if vsbmc else 0}"]
        if search_param:
            parts.append(f"search_param={int(search_param)}")
    return "minterpolate=" + ":".join(parts)


def build_interpolate_args(
    src: Path,
    dst: Path,
    *,
    target_fps: float,
    mi_mode: str = "mci",
    mc_mode: str = "obmc",
    me_mode: str = "bilat",
    vsbmc: bool = False,
    search_param: int | None = 16,
    crf: int = 18,
    preset: str = "medium",
    audio_copy: bool = True,
) -> list[str]:
    """补帧（提升帧率）ffmpeg 参数（单进程整片处理）。"""
    args = ["-i", str(src), "-vf", build_interpolate_filter(
        target_fps,
        mi_mode=mi_mode,
        mc_mode=mc_mode,
        me_mode=me_mode,
        vsbmc=vsbmc,
        search_param=search_param,
    )]
    args += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
    args += ["-c:a", "copy"] if audio_copy else ["-c:a", "aac", "-b:a", "192k"]
    args += ["-movflags", "+faststart", "-y", str(dst)]
    return args


def build_interpolate_segment_args(
    src: Path,
    dst: Path,
    *,
    start: float,
    duration: float,
    target_fps: float,
    mi_mode: str = "mci",
    mc_mode: str = "obmc",
    me_mode: str = "bilat",
    vsbmc: bool = False,
    search_param: int | None = 16,
    crf: int = 18,
    preset: str = "veryfast",
    margin: float = 0.15,
) -> list[str]:
    """补帧的「单个时间片段」ffmpeg 参数（供多进程并行）。

    `minterpolate` 不支持 slice threading，单个 ffmpeg 进程只能吃满 1 个核，
    16 核机器上 99% 的 CPU 都在闲置。因此把时间轴切成 N 段、每段独立进程处理，
    再用 concat 拼接，是多核机器上唯一可行的提速手段。

    `margin` 额外多取一点尾巴，用于抵消 `minterpolate` 在片段起点丢弃的首帧
    （每段固定少 2~3 帧）。多出来的部分由最终 `-t 总时长` 裁掉，保证音画同步。
    """
    seg_duration = max(duration + margin, 0.1)
    args = [
        "-ss", f"{max(start, 0):.3f}",
        "-t", f"{seg_duration:.3f}",
        "-i", str(src),
        "-vf", build_interpolate_filter(
            target_fps,
            mi_mode=mi_mode,
            mc_mode=mc_mode,
            me_mode=me_mode,
            vsbmc=vsbmc,
            search_param=search_param,
        ),
        "-an",
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
        "-y", str(dst),
    ]
    return args


# --------------------------------------------------------------------------
# 图片处理（封面裁剪）
# --------------------------------------------------------------------------

def crop_image(
    src: Path,
    dst: Path,
    *,
    ratio: str = "16:9",
    width: int | None = None,
    height: int | None = None,
    mode: str = "cover",
    anchor: str = "center",
    fmt: str = "jpg",
) -> tuple[int, int]:
    """裁剪图片，返回输出尺寸。依赖 Pillow。"""
    try:
        from PIL import Image
    except ImportError as exc:
        raise tool_unavailable(["Pillow"]) from exc

    if ratio == "custom":
        if not width or not height:
            raise AppError(ErrorCode.VALIDATION_ERROR, "自定义比例时必须提供 width 与 height")
        target_w, target_h = int(width), int(height)
    else:
        try:
            rw, rh = (float(x) for x in ratio.split(":"))
        except ValueError as exc:
            raise AppError(ErrorCode.VALIDATION_ERROR, f"比例格式无效：{ratio}") from exc
        base_w = width or 1920
        target_w = int(base_w)
        target_h = int(base_w * rh / rw)

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        img = img.convert("RGB")
        if mode == "stretch":
            out = img.resize((target_w, target_h), Image.LANCZOS)
        elif mode == "contain":
            out = Image.new("RGB", (target_w, target_h), (0, 0, 0))
            fitted = img.copy()
            fitted.thumbnail((target_w, target_h), Image.LANCZOS)
            out.paste(fitted, ((target_w - fitted.width) // 2, (target_h - fitted.height) // 2))
        else:  # cover
            scale = max(target_w / img.width, target_h / img.height)
            resized = img.resize((max(int(img.width * scale), target_w), max(int(img.height * scale), target_h)), Image.LANCZOS)
            left, top = _anchor_offset(resized.width - target_w, resized.height - target_h, anchor)
            out = resized.crop((left, top, left + target_w, top + target_h))

        pil_fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP"}.get(fmt.lower(), "JPEG")
        out.save(dst, pil_fmt, quality=92)
    return target_w, target_h


def _anchor_offset(dx: int, dy: int, anchor: str) -> tuple[int, int]:
    hor = "center"
    ver = "center"
    if "left" in anchor:
        hor = "left"
    elif "right" in anchor:
        hor = "right"
    if "top" in anchor:
        ver = "top"
    elif "bottom" in anchor:
        ver = "bottom"
    left = 0 if hor == "left" else dx if hor == "right" else dx // 2
    top = 0 if ver == "top" else dy if ver == "bottom" else dy // 2
    return max(left, 0), max(top, 0)


def copy_file(src: Path, dst: Path) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return dst
