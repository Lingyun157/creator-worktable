"""剪辑决策表（EDL）：把「素材 + 文案 + 剪辑要求」翻译成可执行的剪辑指令。

设计思路与分镜一致——**模型只输出数据，不输出命令**。

不让模型直接写 ffmpeg 命令的原因很实际：一句 `-filter_complex` 写错就是整单
失败，而且报错信息对用户毫无意义（"Invalid stream specifier"）。EDL 是一层窄
接口，模型可以自由发挥节奏、选取与转场，但落到执行层只有十来个确定字段，
每一项都能被逐条纠正。

真正需要模型做判断的只有一件事：**哪段素材适合哪句文案**。剩下的都是约束，
交给这里的规整逻辑处理。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from typing import Any

from app.core.constants import ErrorCode
from app.core.errors import AppError

#: 转场是闭合枚举，执行层只实现这几个
TRANSITIONS = ("cut", "fade", "dissolve", "slide", "wipe")

#: 单段时长下限：低于 0.6 秒观众来不及看清，且转场会吃掉大半
MIN_CLIP = 0.8
MAX_SPEED = 4.0
MIN_SPEED = 0.25

EDIT_SYSTEM = """你是一位经验丰富的短视频剪辑师。用户给你一批已拍好的素材、一份文案、
以及他对剪辑手法的要求。你的任务是把它们排成一条时间线。

严格输出一个 JSON 对象，不要任何解释文字、不要 markdown 代码块。字段：

{
  "title": "成片标题，不超过 20 字",
  "logline": "一句话说明这条片子的叙事思路，不超过 40 字",
  "pace": "slow / medium / fast，整体节奏判断",
  "grade": "调色倾向的英文短语，如 warm cinematic / cool teal / natural",
  "timeline": [
    {
      "material_id": 素材编号（必须来自输入清单）,
      "in": 3.2,
      "out": 7.8,
      "speed": 1.0,
      "volume": 0.0,
      "caption": "这一段出现的字幕文案，可以留空",
      "transition": "cut",
      "transition_duration": 0.0
    }
  ]
}

硬性要求（不满足会被程序纠正，请一次写对）：
- in / out 是相对该素材自身的时间（秒），必须满足 0 <= in < out <= 素材时长
- out - in 至少 0.8 秒；单段时长 =（out - in）/ speed，建议落在 1.5~6 秒
- speed 取 0.5~2.0，只有当用户明确要求变速时才偏离 1.0
- volume 取 0~1，是这一段原声的音量。整片以字幕叙事时用 0；需要现场声时给 0.3~0.7
- transition 只能取 cut / fade / dissolve / slide / wipe
- transition_duration 只在非 cut 时有意义，取 0.2~0.8 秒，且不能超过相邻两段中较短一段时长的 1/3
- 第一段必须是 cut（片头不需要入场转场）
- 每个素材至少被使用一次；同一素材可以被切成多段使用，但时间段不能重叠
- timeline 顺序即播放顺序，必须构成一条完整叙事，不能只堆砌画面
- caption 要和画面内容对应：文案说了什么，就该给能看到那件事的素材
"""


@dataclass(slots=True)
class EditSource:
    """一段可参与剪辑的素材。"""

    material_id: int
    title: str
    duration: float
    path: str
    width: int | None = None
    height: int | None = None
    note: str = ""

    @property
    def aspect(self) -> str:
        if self.width and self.height:
            return f"{self.width}x{self.height}"
        return "未知"

    def brief(self, order: int) -> str:
        """给模型看的一行素材简介。"""
        parts = [
            f"[{order}] material_id={self.material_id}",
            f"标题：{self.title or '未命名'}",
            f"时长：{self.duration:.1f}s",
            f"分辨率：{self.aspect}",
        ]
        if self.note:
            parts.append(f"画面描述：{self.note}")
        return " | ".join(parts)


@dataclass(slots=True)
class EditClip:
    """时间线上的一段。"""

    index: int
    material_id: int
    start: float  # 素材内入点
    end: float  # 素材内出点
    speed: float = 1.0
    volume: float = 0.0
    caption: str = ""
    transition: str = "cut"
    transition_duration: float = 0.0
    #: 执行层回填：素材真实路径
    path: str = ""

    @property
    def source_length(self) -> float:
        """这一段消耗的素材长度（未变速前）。"""
        return max(0.0, self.end - self.start)

    @property
    def duration(self) -> float:
        """这一段在成片里占据的时长（变速后）。"""
        return self.source_length / self.speed if self.speed > 0 else self.source_length


@dataclass(slots=True)
class EditPlan:
    """整条时间线。"""

    title: str = ""
    logline: str = ""
    pace: str = "medium"
    grade: str = ""
    clips: list[EditClip] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return round(sum(c.duration for c in self.clips), 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "logline": self.logline,
            "pace": self.pace,
            "grade": self.grade,
            "duration": self.duration,
            "clips": [
                {
                    "index": c.index,
                    "material_id": c.material_id,
                    "in": round(c.start, 2),
                    "out": round(c.end, 2),
                    "speed": round(c.speed, 2),
                    "volume": round(c.volume, 2),
                    "caption": c.caption,
                    "transition": c.transition,
                    "transition_duration": round(c.transition_duration, 2),
                    "duration": round(c.duration, 2),
                }
                for c in self.clips
            ],
        }


# --------------------------------------------------------------------------
# 提示词
# --------------------------------------------------------------------------


def build_edit_prompt(
    *,
    sources: list[EditSource],
    copy_text: str,
    style_request: str,
    target_duration: float | None,
    keep_audio: bool,
) -> tuple[str, str]:
    """组装剪辑阶段的两段提示词。"""
    lines = ["【可用素材】"]
    for i, src in enumerate(sources, start=1):
        lines.append(src.brief(i))

    lines.append("")
    lines.append("【文案】")
    copy_lines = [ln.strip() for ln in (copy_text or "").splitlines() if ln.strip()]
    if len(copy_lines) >= 2:
        lines.append(f"以下是已经按段落分好的文案，共 {len(copy_lines)} 行，请让时间线段数与之一致：")
        for i, ln in enumerate(copy_lines, start=1):
            lines.append(f"  {i}. {ln}")
    elif copy_lines:
        lines.append(copy_lines[0])
        lines.append("（文案未分段，请你根据语义自行断句，每句一条 caption）")
    else:
        lines.append("（用户没有提供文案，请只做画面剪辑，caption 全部留空）")

    lines.append("")
    lines.append("【剪辑要求】")
    lines.append((style_request or "").strip() or "按素材本身节奏自然剪辑，转场克制。")

    lines.append("")
    lines.append("【其他约束】")
    if target_duration and target_duration > 0:
        lines.append(f"- 成片总时长目标约 {target_duration:g} 秒，允许 ±15% 偏差")
    else:
        lines.append("- 成片总时长不设硬指标，按文案长度和素材节奏自然决定")
    if keep_audio:
        lines.append("- 需要保留现场原声（volume 给 0.3~0.8，避免削波）")
    else:
        lines.append("- 整片静音，所有 segment 的 volume 都给 0")
    lines.append("- 直接输出 JSON，不要任何解释")

    return EDIT_SYSTEM, "\n".join(lines)


# --------------------------------------------------------------------------
# 规整
# --------------------------------------------------------------------------


def normalize_plan(
    data: Any,
    *,
    sources: list[EditSource],
    target_duration: float | None = None,
) -> EditPlan:
    """把模型的自由发挥收敛到执行层能处理的范围内。

    纠偏优先级：**成片能出来** > 素材用全 > 时长贴近目标 > 文案对应。
    理由和分镜一样：剪辑判断错了观众顶多觉得"剪得一般"，
    但一个越界的 in/out 会让整单任务失败。
    """
    if not isinstance(data, dict) or not isinstance(data.get("timeline"), list):
        raise AppError(ErrorCode.INTERNAL_ERROR, "剪辑方案生成失败：模型未返回 timeline 数组")

    by_id = {s.material_id: s for s in sources}
    raw_clips = [c for c in data["timeline"] if isinstance(c, dict)]
    if not raw_clips:
        raise AppError(ErrorCode.INTERNAL_ERROR, "剪辑方案生成失败：timeline 为空")

    # 模型偶尔会编造素材编号或干脆不写，统一按出现顺序兜底到真实素材
    fallback_order = [s.material_id for s in sources]
    clips: list[EditClip] = []
    for i, raw in enumerate(raw_clips):
        source = _resolve_source(raw.get("material_id"), by_id, fallback_order[i % len(fallback_order)])
        if source is None:
            continue
        clip = _build_clip(raw, source=source, index=len(clips) + 1)
        if clip is not None:
            clips.append(clip)

    if not clips:
        raise AppError(ErrorCode.INTERNAL_ERROR, "剪辑方案生成失败：没有可用的有效片段")

    clips = _ensure_all_sources_used(clips, sources)
    clips = _dedupe_overlaps(clips, by_id)
    if target_duration and target_duration > 0:
        clips = _fit_duration(clips, target_duration, by_id)
    clips = _repair_transitions(clips)

    for i, clip in enumerate(clips, start=1):
        clip.index = i
        clip.path = by_id[clip.material_id].path if clip.material_id in by_id else ""

    return EditPlan(
        title=str(data.get("title") or "")[:20],
        logline=str(data.get("logline") or "")[:60],
        pace=_one_of(str(data.get("pace") or ""), ("slow", "medium", "fast"), "medium"),
        grade=str(data.get("grade") or "")[:60],
        clips=clips,
    )


def _resolve_source(value: Any, by_id: dict[int, EditSource], fallback_id: int) -> EditSource | None:
    try:
        mid = int(value)
    except (TypeError, ValueError):
        mid = fallback_id
    src = by_id.get(mid)
    if src is None:
        # 编号对不上（模型自己造了 id），退回兜底素材而不是整段丢弃
        src = by_id.get(fallback_id)
    return src


def _build_clip(raw: dict[str, Any], *, source: EditSource, index: int) -> EditClip | None:
    """把一条原始记录变成合法片段；彻底无法成立时返回 None。"""
    total = max(0.1, float(source.duration or 0))
    start = _to_float(raw.get("in"), 0.0)
    end = _to_float(raw.get("out"), 0.0)

    # 常见错误：模型把 in/out 写成 0/0、或者给了超出素材长度的值
    if end <= start:
        start, end = 0.0, min(total, 3.0)
    start = max(0.0, min(start, total - MIN_CLIP))
    end = max(start + MIN_CLIP, min(end, total))
    if end - start < MIN_CLIP:
        return None

    speed = _clamp(_to_float(raw.get("speed"), 1.0), MIN_SPEED, MAX_SPEED)
    volume = _clamp(_to_float(raw.get("volume"), 0.0), 0.0, 1.0)
    transition = _one_of(str(raw.get("transition") or "cut").strip().lower(), TRANSITIONS, "cut")
    transition_duration = _clamp(_to_float(raw.get("transition_duration"), 0.3), 0.0, 0.8)
    if transition == "cut":
        transition_duration = 0.0

    return EditClip(
        index=index,
        material_id=source.material_id,
        start=round(start, 3),
        end=round(end, 3),
        speed=speed,
        volume=volume,
        caption=str(raw.get("caption") or "")[:60].strip(),
        transition=transition,
        transition_duration=transition_duration,
        path=source.path,
    )


def _ensure_all_sources_used(clips: list[EditClip], sources: list[EditSource]) -> list[EditClip]:
    """用户导入了 6 个素材，成片里就该出现 6 个素材。

    模型经常只用前两三个（因为文案短），这样用户会觉得"我给的素材它没看"。
    缺失的按顺序补在结尾，各取素材中段 2 秒，不配字幕。
    """
    used = {c.material_id for c in clips}
    for src in sources:
        if src.material_id in used:
            continue
        total = max(MIN_CLIP, float(src.duration or 0))
        length = min(2.5, total)
        start = max(0.0, (total - length) / 2)
        clips.append(
            EditClip(
                index=len(clips) + 1,
                material_id=src.material_id,
                start=round(start, 3),
                end=round(start + length, 3),
                speed=1.0,
                volume=0.0,
                caption="",
                transition="cut",
                transition_duration=0.0,
                path=src.path,
            )
        )
    return clips


def _dedupe_overlaps(clips: list[EditClip], by_id: dict[int, EditSource]) -> list[EditClip]:
    """同一素材被切多段时，保证时间段不重叠。

    重叠会让成片出现"同一秒画面播两遍"，观众第一反应是软件出 bug 了。
    """
    taken: dict[int, list[tuple[float, float]]] = {}
    result: list[EditClip] = []
    for clip in clips:
        spans = taken.setdefault(clip.material_id, [])
        if all(clip.end <= s or clip.start >= e for s, e in spans):
            spans.append((clip.start, clip.end))
            result.append(clip)
            continue

        # 找一段还没被占用的同长度区间，找不到就丢弃这一段
        total = max(MIN_CLIP, float(by_id[clip.material_id].duration or 0))
        length = min(clip.source_length, total)
        cursor = 0.0
        placed = False
        while cursor + length <= total + 1e-6:
            candidate = (cursor, cursor + length)
            if all(candidate[1] <= s or candidate[0] >= e for s, e in spans):
                clip.start, clip.end = round(cursor, 3), round(cursor + length, 3)
                spans.append(candidate)
                result.append(clip)
                placed = True
                break
            cursor += 0.5
        if not placed:
            continue
    return result


def _fit_duration(
    clips: list[EditClip], target: float, by_id: dict[int, EditSource]
) -> list[EditClip]:
    """整体缩放时长，让总时长贴近目标。

    只调整出点，不动入点——入点是模型选的开头，改了往往会切到无意义的画面。
    """
    total = sum(c.duration for c in clips)
    if total <= 0:
        return clips
    ratio = target / total
    if 0.85 <= ratio <= 1.15:
        return clips

    for clip in clips:
        total_len = max(MIN_CLIP, float(by_id[clip.material_id].duration or 0))
        wanted = clip.source_length * ratio
        # 出点不能越过素材末尾
        new_len = _clamp(wanted, MIN_CLIP, max(MIN_CLIP, total_len - clip.start))
        clip.end = round(clip.start + new_len, 3)
    return clips


def _repair_transitions(clips: list[EditClip]) -> list[EditClip]:
    """转场时长不能超过相邻片段时长的 1/3，否则 xfade 会吃掉整段画面。"""
    if not clips:
        return clips
    clips[0].transition = "cut"
    clips[0].transition_duration = 0.0
    for i, clip in enumerate(clips):
        if clip.transition == "cut":
            clip.transition_duration = 0.0
            continue
        neighbors = [clip.duration]
        if i > 0:
            neighbors.append(clips[i - 1].duration)
        limit = max(0.0, min(neighbors) / 3)
        if limit < 0.2:
            clip.transition = "cut"
            clip.transition_duration = 0.0
        else:
            # 向下取整而非四舍五入：0.6667 舍成 0.67 就超过了 1/3，虽然无伤大雅，
            # 但「转场不超过邻段 1/3」是这条链路的硬约束，不该有例外
            clip.transition_duration = math.floor(min(clip.transition_duration or 0.3, limit) * 100) / 100
    return clips


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------


def _to_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _one_of(value: str, allowed: tuple[str, ...], default: str) -> str:
    low = value.strip().lower()
    return low if low in allowed else default


def plan_to_json(plan: EditPlan) -> str:
    """调试用：把计划序列化成可读 JSON。"""
    return json.dumps(plan.to_dict(), ensure_ascii=False, indent=2)
