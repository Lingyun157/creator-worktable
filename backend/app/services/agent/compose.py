"""剪辑执行：按 EDL 用 ffmpeg 把素材真的剪成一条片子。

为什么要「先分段标准化，再拼接」而不是一条命令搞定？

素材来源五花八门——手机竖拍的带旋转元数据、录屏的 30fps、相机拍的 50fps、
还有的干脆没有音轨。xfade 要求所有输入的分辨率、像素格式、SAR、时基完全一致，
差一点就报 "Input link parameters do not match"。与其在 filter 里写一堆
条件分支，不如每段先老老实实转成同规格的中间文件，拼接阶段就只剩纯粹的
时间线问题。代价是多一次编码，但 6 段 1080P 也就几十秒。

拼接用 xfade 而非 concat demuxer，是因为要有转场；硬切用 duration≈0 的
xfade 近似，肉眼等价，换来实现只有一条路径，少了「两条链路都得维护」的麻烦。
"""

from __future__ import annotations

import logging
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.agent.editing import EditClip, EditPlan
from app.services import media

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float], None]
ControlCallback = Callable[[], None]

#: 硬切在 xfade 里的近似时长（秒）。一帧都不到，肉眼等同直切
_CUT_DURATION = 0.04

#: 字幕字体：Windows 自带，不依赖用户装字体
_SUBTITLE_FONT = "Microsoft YaHei"


@dataclass(slots=True)
class ComposeSpec:
    """输出规格。"""

    width: int = 1920
    height: int = 1080
    fps: int = 30
    #: cover = 裁切填满（默认，短视频更常见）；contain = 加黑边保留全画面
    fit: str = "cover"
    crf: int = 19
    preset: str = "veryfast"
    audio_bitrate: str = "192k"

    @property
    def resolution(self) -> str:
        return f"{self.width}x{self.height}"


# --------------------------------------------------------------------------
# 主流程
# --------------------------------------------------------------------------


def compose(
    plan: EditPlan,
    *,
    out_file: Path,
    work_dir: Path,
    spec: ComposeSpec | None = None,
    on_progress: ProgressCallback | None = None,
    check_control: ControlCallback | None = None,
) -> Path:
    """把 EDL 执行成 MP4。

    Args:
        plan: 已规整的剪辑计划（`normalize_plan` 的产物）。
        out_file: 成片输出路径。
        work_dir: 中间文件目录，调用方负责是否存在。
        spec: 输出规格；不传用 1080P30 / cover。

    Raises:
        AppError: 素材缺失、ffmpeg 不可用或编码失败。
    """
    spec = spec or ComposeSpec()
    if not plan.clips:
        raise AppError(ErrorCode.INTERNAL_ERROR, "剪辑计划为空，没有可合成的片段")
    media.require_ffmpeg()

    work_dir.mkdir(parents=True, exist_ok=True)
    seg_dir = work_dir / "segments"
    if seg_dir.exists():
        shutil.rmtree(seg_dir, ignore_errors=True)
    seg_dir.mkdir(parents=True, exist_ok=True)

    # ---- 1. 逐段标准化（占总进度 75%） ----
    segments: list[Path] = []
    for i, clip in enumerate(plan.clips, start=1):
        _check(check_control)
        if not clip.path or not Path(clip.path).is_file():
            raise AppError(
                ErrorCode.NOT_FOUND,
                f"第 {i} 段引用的素材文件不存在：{Path(clip.path).name if clip.path else '（空路径）'}",
            )

        seg_path = seg_dir / f"seg_{i:03d}.mp4"
        base = (i - 1) / len(plan.clips) * 75.0
        span = 75.0 / len(plan.clips)

        def _seg_progress(pct: float, _base: float = base, _span: float = span, _i: int = i) -> None:
            _report(on_progress, min(_base + pct / 100 * _span, 74.0), "正在处理素材", _i, len(plan.clips))

        _normalize_segment(clip, spec=spec, out_path=seg_path, on_progress=_seg_progress, check_control=check_control)
        segments.append(seg_path)

    # 用真实时长算时间轴：理论值会因为容器/帧率取整差几十毫秒，累积到第 6 段就明显了
    durations = [_segment_duration(p) for p in segments]
    if any(d <= 0 for d in durations):
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "片段标准化后时长为 0，素材可能损坏")

    # ---- 2. 字幕 ----
    _check(check_control)
    _report(on_progress, 78.0, "正在生成字幕")
    ass_path = work_dir / "captions.ass"
    _write_ass(plan, durations, spec=spec, out_path=ass_path)

    # ---- 3. 拼接 ----
    final_tmp = work_dir / "composed.mp4"
    if final_tmp.exists():
        final_tmp.unlink()

    try:
        _join_with_xfade(
            segments,
            clips=plan.clips,
            durations=durations,
            spec=spec,
            ass_path=ass_path,
            out_path=final_tmp,
            on_progress=on_progress,
            check_control=check_control,
        )
    except AppError as exc:
        # 转场链路是整条流程里最脆的一环（时基/帧数取整都可能踩到），
        # 但用户的素材和文案都没问题，不该因为一个转场整单失败。
        logger.warning("转场拼接失败，降级为硬切：%s", exc.message)
        _report(on_progress, 80.0, "转场拼接失败，改用硬切重试")
        _join_hardcut(
            segments,
            clips=plan.clips,
            spec=spec,
            ass_path=ass_path,
            out_path=final_tmp,
            on_progress=on_progress,
            check_control=check_control,
        )

    if not final_tmp.is_file() or final_tmp.stat().st_size == 0:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "合成未产出有效视频文件")

    out_file.parent.mkdir(parents=True, exist_ok=True)
    if out_file.exists():
        out_file.unlink()
    shutil.move(str(final_tmp), str(out_file))

    # 中间片段可以删了，字幕留着方便排查"字幕对不上"的问题
    shutil.rmtree(seg_dir, ignore_errors=True)
    _report(on_progress, 100.0, "成片已生成")
    return out_file


# --------------------------------------------------------------------------
# 分段标准化
# --------------------------------------------------------------------------


def _normalize_segment(
    clip: EditClip,
    *,
    spec: ComposeSpec,
    out_path: Path,
    on_progress: ProgressCallback | None,
    check_control: ControlCallback | None,
) -> None:
    """把一段素材裁到 in/out、统一规格、按需变速。"""
    info = media.probe(clip.path)
    has_audio = bool(info.get("has_audio"))

    args: list[str] = [
        "-ss", f"{clip.start:.3f}",
        "-t", f"{clip.source_length:.3f}",
        "-i", str(clip.path),
    ]

    # 无音轨的素材补一条静音轨：后续 acrossfade 要求每路都有音频流
    if not has_audio:
        args += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]

    vf = [
        f"fps={spec.fps}",
        _scale_filter(spec),
        "setsar=1",
    ]
    if abs(clip.speed - 1.0) > 0.01:
        # setpts 放在 fps 之前：变速后先改时间戳，再按新时间轴重采样
        vf.append(f"setpts=PTS/{clip.speed:.4f}")

    af_parts: list[str] = []
    if abs(clip.speed - 1.0) > 0.01:
        af_parts.append(_atempo_chain(clip.speed))
    af_parts.append(f"volume={clip.volume:.3f}")
    af_parts.append("aresample=48000")
    af = ",".join(af_parts)

    args += ["-map", "0:v:0"]
    args += ["-map", "0:a:0" if has_audio else "1:a:0"]
    args += ["-vf", ",".join(vf), "-af", af]
    args += [
        "-c:v", "libx264",
        "-preset", spec.preset,
        "-crf", str(spec.crf),
        "-pix_fmt", "yuv420p",
        "-profile:v", "high",
        "-c:a", "aac",
        "-b:a", spec.audio_bitrate,
        "-ac", "2",
        "-ar", "48000",
        "-shortest",
        "-movflags", "+faststart",
        str(out_path),
    ]

    media.run_ffmpeg(
        args,
        duration=clip.source_length,
        on_progress=on_progress,
        check_control=check_control,
        timeout=1800,
    )
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "片段标准化未产出文件")


def _scale_filter(spec: ComposeSpec) -> str:
    w, h = spec.width, spec.height
    if spec.fit == "contain":
        return (
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
    # cover：等比放大到能盖住画布再居中裁切，不留黑边
    return f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"


def _atempo_chain(speed: float) -> str:
    """atempo 单级只接受 0.5~2.0，超出范围需要串联。"""
    parts: list[str] = []
    remain = speed
    while remain > 2.0:
        parts.append("atempo=2.0")
        remain /= 2.0
    while remain < 0.5:
        parts.append("atempo=0.5")
        remain /= 0.5
    parts.append(f"atempo={remain:.4f}")
    return ",".join(parts)


def _segment_duration(path: Path) -> float:
    info = media.probe(path)
    return float(info.get("duration") or 0.0)


# --------------------------------------------------------------------------
# 拼接
# --------------------------------------------------------------------------


def _join_with_xfade(
    segments: list[Path],
    *,
    clips: list[EditClip],
    durations: list[float],
    spec: ComposeSpec,
    ass_path: Path,
    out_path: Path,
    on_progress: ProgressCallback | None,
    check_control: ControlCallback | None,
) -> None:
    """xfade 链式拼接。转场时长按 EDL，硬切用极小值近似。"""
    args: list[str] = []
    for seg in segments:
        args += ["-i", str(seg)]

    total = sum(durations) - sum(_xfade_duration(c, d) for c, d in zip(clips, durations))
    filters: list[str] = []

    # 视频链：v0 = 0∪1，v1 = v0∪2，依此类推
    v_label = "0:v"
    a_label = "0:a"
    acc = durations[0]
    for i in range(1, len(segments)):
        # 上一段与当前段之间的转场，取决于「当前段」声明的 transition
        trans = _xfade_transition_name(clips[i].transition)
        tdur = _xfade_duration(clips[i], durations[i])
        offset = max(0.0, acc - tdur)

        next_v = f"vx{i}"
        next_a = f"ax{i}"
        filters.append(
            f"[{v_label}][{i}:v]xfade=transition={trans}:duration={tdur:.3f}:offset={offset:.3f}[{next_v}]"
        )
        filters.append(f"[{a_label}][{i}:a]acrossfade=d={tdur:.3f}:c1=tri:c2=tri[{next_a}]")
        v_label, a_label = next_v, next_a
        acc = offset + durations[i]

    # 字幕在最后统一烧入，避免每条分支都要带一遍滤镜
    sub_filter = f"subtitles=filename={_escape_filter_path(ass_path)}"
    filters.append(f"[{v_label}]{sub_filter}[vout]")

    args += [
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
        "-map", f"[{a_label}]",
        "-c:v", "libx264",
        "-preset", spec.preset,
        "-crf", str(spec.crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", spec.audio_bitrate,
        "-movflags", "+faststart",
        str(out_path),
    ]

    media.run_ffmpeg(
        args,
        duration=total,
        on_progress=_map_range(on_progress, 80.0, 99.0),
        check_control=check_control,
        timeout=3600,
    )


def _join_hardcut(
    segments: list[Path],
    *,
    clips: list[EditClip],
    spec: ComposeSpec,
    ass_path: Path,
    out_path: Path,
    on_progress: ProgressCallback | None,
    check_control: ControlCallback | None,
) -> None:
    """降级路径：全部硬切。所有转场信息丢弃，但保证能出片。"""
    args: list[str] = []
    for seg in segments:
        args += ["-i", str(seg)]

    n = len(segments)
    pairs = "".join(f"[{i}:v][{i}:a]" for i in range(n))
    filters = [f"{pairs}concat=n={n}:v=1:a=1[vcat][acat]"]
    filters.append(f"[vcat]subtitles=filename={_escape_filter_path(ass_path)}[vout]")

    total = sum(max(0.1, float(media.probe(s).get("duration") or 1.0)) for s in segments)

    args += [
        "-filter_complex", ";".join(filters),
        "-map", "[vout]",
        "-map", "[acat]",
        "-c:v", "libx264",
        "-preset", spec.preset,
        "-crf", str(spec.crf),
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", spec.audio_bitrate,
        "-movflags", "+faststart",
        str(out_path),
    ]

    media.run_ffmpeg(
        args,
        duration=total,
        on_progress=_map_range(on_progress, 80.0, 99.0),
        check_control=check_control,
        timeout=3600,
    )


def _xfade_transition_name(transition: str) -> str:
    """把 EDL 的转场名映射到 ffmpeg xfade 的转场名。"""
    return {
        "cut": "fade",
        "fade": "fade",
        "dissolve": "dissolve",
        "slide": "slideleft",
        "wipe": "wiperight",
    }.get(transition, "fade")


def _xfade_duration(clip: EditClip, duration: float) -> float:
    """实际使用的转场时长：硬切给极小值，其余不超过该段时长的 1/3。"""
    if clip.transition == "cut" or clip.transition_duration <= 0:
        return _CUT_DURATION
    return max(_CUT_DURATION, min(clip.transition_duration, duration / 3))


# --------------------------------------------------------------------------
# 字幕
# --------------------------------------------------------------------------


def _write_ass(
    plan: EditPlan,
    durations: list[float],
    *,
    spec: ComposeSpec,
    out_path: Path,
) -> None:
    """生成 ASS 字幕。时间轴按成片（含转场重叠）计算，不是素材时间。"""
    font_size = max(28, int(spec.height * 0.048))
    outline = max(2, int(spec.height * 0.0035))
    shadow = max(1, int(spec.height * 0.0018))
    margin_v = int(spec.height * 0.09)
    margin_lr = int(spec.width * 0.08)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {spec.width}
PlayResY: {spec.height}
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{_SUBTITLE_FONT},{font_size},&H00FFFFFF,&H000000FF,&H00101010,&H64000000,-1,0,0,0,100,100,2,0,1,{outline},{shadow},2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines: list[str] = [header]
    cursor = 0.0
    for i, clip in enumerate(plan.clips):
        dur = durations[i] if i < len(durations) else clip.duration
        if clip.caption:
            # 字幕从转场结束后开始，到本段结束前收住，避免压在下一段画面上
            lead = _xfade_duration(clip, dur) if i > 0 else 0.0
            start = cursor + lead
            end = cursor + dur - 0.05
            if end - start >= 0.4:
                lines.append(
                    f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Caption,,0,0,0,,"
                    f"{_ass_escape(clip.caption)}"
                )
        # 下一段起点 = 本段起点 + 本段时长 - 与下一段的转场重叠
        next_overlap = _xfade_duration(plan.clips[i + 1], durations[i + 1]) if i + 1 < len(plan.clips) else 0.0
        cursor += dur - next_overlap

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours:d}:{minutes:02d}:{secs:05.2f}"


def _ass_escape(text: str) -> str:
    """ASS 里大括号是样式覆盖语法，正文里必须转义掉。"""
    return text.replace("\\", "＼").replace("{", "（").replace("}", "）").replace("\n", " ")


def _escape_filter_path(path: Path) -> str:
    """把路径塞进 filter 参数：Windows 盘符冒号和反斜杠都要转义。"""
    text = str(path.resolve()).replace("\\", "/")
    text = text.replace(":", "\\:").replace("'", "\\'")
    return f"'{text}'"


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------


def _report(
    on_progress: ProgressCallback | None,
    pct: float,
    message: str,
    index: int | None = None,
    total: int | None = None,
) -> None:
    if on_progress is None:
        return
    if index is not None and total is not None and message == "正在处理素材":
        message = f"正在处理素材（{index}/{total}）"
    on_progress(max(0.0, min(pct, 99.5)))


def _map_range(cb: ProgressCallback | None, low: float, high: float) -> ProgressCallback | None:
    """把 ffmpeg 的 0~100 映射到整条流水线的区间。"""
    if cb is None:
        return None
    span = high - low

    def _wrapped(pct: float) -> None:
        cb(low + max(0.0, min(pct, 100.0)) / 100 * span)

    return _wrapped


def _check(check_control: ControlCallback | None) -> None:
    if check_control is not None:
        check_control()
