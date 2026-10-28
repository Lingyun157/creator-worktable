"""Agent 编排：剧本 → 分镜 → 配图 → props.json → 渲染。

每一步的中间产物都落盘到 `runs/<task_id>/`，好处有两个：
1. 失败可复现——用户能看到卡在哪一步、模型到底吐了什么；
2. 重渲染不用重新烧一遍模型费用。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.agent.image_gen import ImageClient
from app.services.agent.llm import LLMClient
from app.services.agent.prompts import (
    MOTIONS,
    TRANSITIONS,
    build_script_prompt,
    build_storyboard_prompt,
    compose_image_prompt,
)

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[float, str], None]
ControlCallback = Callable[[], None]

ASPECT_SIZES: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
    "4:3": (1440, 1080),
}

DEFAULT_THEME = {"background": "#0B0B0F", "accent": "#FF5C8A", "text": "#FFFFFF"}

# 单镜时长上下限（秒）：太短看不清，太长节奏垮
MIN_SHOT = 2.0
MAX_SHOT = 8.0


@dataclass(slots=True)
class AgentRun:
    """一次创作的产物与中间状态。"""

    task_id: str
    prompt: str
    duration: float
    aspect: str
    work_dir: Path
    style: str | None = None
    script: dict[str, Any] = field(default_factory=dict)
    storyboard: dict[str, Any] = field(default_factory=dict)
    props: dict[str, Any] = field(default_factory=dict)
    images: dict[int, Path] = field(default_factory=dict)
    video_path: Path | None = None

    @property
    def images_dir(self) -> Path:
        return self.work_dir / "images"


class AgentPipeline:
    """把一次自然语言创作跑成 MP4。"""

    def __init__(
        self,
        *,
        llm: LLMClient,
        image: ImageClient | None,
        run: AgentRun,
        on_progress: ProgressCallback | None = None,
        check_control: ControlCallback | None = None,
        with_images: bool = True,
    ) -> None:
        self.llm = llm
        self.image = image
        self.run_ = run
        self.on_progress = on_progress
        self.check_control = check_control
        self.with_images = with_images and image is not None

    # ---------- 主流程 ----------

    def run(self) -> AgentRun:
        run = self.run_
        run.work_dir.mkdir(parents=True, exist_ok=True)
        run.images_dir.mkdir(parents=True, exist_ok=True)

        self._check()

        # 1) 剧本
        self._report(5, "正在创作剧本")
        run.script = self._write_script()
        self._dump("script.json", run.script)

        # 2) 分镜
        self._check()
        self._report(18, "正在拆分镜")
        run.storyboard = self._write_storyboard(run.script)
        self._dump("storyboard.json", run.storyboard)

        # 3) 配图
        if self.with_images:
            self._check()
            self._report(30, "正在生成分镜配图")
            self._draw_images()
        else:
            self._report(30, "已跳过配图（纯文字排版）")

        # 4) props（交给 Remotion 的渲染输入）
        self._check()
        run.props = self._build_props()
        self._dump("props.json", run.props)

        self._report(70, "分镜与素材已就绪")
        return run

    # ---------- 步骤实现 ----------

    def _write_script(self) -> dict[str, Any]:
        system, user = build_script_prompt(
            prompt=self.run_.prompt,
            duration=self.run_.duration,
            style=self.run_.style,
        )
        data = self.llm.complete_json(system, user)
        if not isinstance(data, dict) or not data.get("scenes"):
            raise AppError(ErrorCode.INTERNAL_ERROR, "剧本生成失败：模型未返回 scenes")
        data.setdefault("title", self.run_.prompt[:20])
        data.setdefault("logline", "")
        # 场景编号强制重排，避免模型跳号
        for i, scene in enumerate(data["scenes"], start=1):
            scene["index"] = i
        return data

    def _write_storyboard(self, script: dict[str, Any]) -> dict[str, Any]:
        system, user = build_storyboard_prompt(
            script=script,
            duration=self.run_.duration,
            aspect=self.run_.aspect,
        )
        data = self.llm.complete_json(system, user)
        return self._normalize_storyboard(data, scene_count=len(script["scenes"]))

    def _draw_images(self) -> None:
        """并发为每个镜头生成配图；失败的镜头留空，由视频层用纯色兜底。"""
        storyboard = self.run_.storyboard
        style_prefix = storyboard.get("style_prefix") or ""
        jobs: list[tuple[str, Path]] = []
        index_map: dict[str, int] = {}
        for scene in storyboard["scenes"]:
            target = self.run_.images_dir / f"scene_{scene['index']:02d}.png"
            prompt = compose_image_prompt(style_prefix, scene.get("image_prompt", ""), self.run_.aspect)
            jobs.append((prompt, target))
            index_map[str(target)] = scene["index"]

        total = len(jobs)
        done = {"n": 0}

        def _on_done(_step: int = 1) -> None:
            done["n"] += 1
            self._check()
            pct = 30 + (done["n"] / max(total, 1)) * 38
            self._report(pct, f"正在生成分镜配图（{done['n']}/{total}）")

        assert self.image is not None
        results = self.image.generate_many(jobs, on_done=_on_done)
        for path_str, path in results.items():
            idx = index_map.get(path_str)
            if idx is not None:
                self.run_.images[idx] = path

        missing = total - len(self.run_.images)
        if missing:
            logger.warning("有 %d 个镜头未生成配图，将使用纯色底", missing)

    def _build_props(self) -> dict[str, Any]:
        """组装 Remotion 组件的输入 props。"""
        storyboard = self.run_.storyboard
        width, height = ASPECT_SIZES.get(self.run_.aspect, (1920, 1080))
        fps = int(storyboard.get("fps") or 30)
        theme = storyboard.get("theme") or DEFAULT_THEME

        scenes: list[dict[str, Any]] = []
        for scene in storyboard["scenes"]:
            idx = scene["index"]
            image_path = self.run_.images.get(idx)
            # 图片放在 --public-dir 指定的目录下，这里只写相对路径
            src = f"images/{image_path.name}" if image_path else ""
            frames = max(1, round(float(scene["duration"]) * fps))
            scenes.append(
                {
                    "index": idx,
                    "src": src,
                    "caption": scene.get("caption") or "",
                    "title": scene.get("title") or "",
                    "durationInFrames": frames,
                    "motion": scene.get("motion") or "zoomIn",
                    "transition": scene.get("transition") or "fade",
                }
            )

        return {
            "fps": fps,
            "width": width,
            "height": height,
            "aspect": self.run_.aspect,
            "theme": {
                "background": theme.get("background", DEFAULT_THEME["background"]),
                "accent": theme.get("accent", DEFAULT_THEME["accent"]),
                "text": theme.get("text", DEFAULT_THEME["text"]),
            },
            "scenes": scenes,
            "totalFrames": sum(s["durationInFrames"] for s in scenes),
        }

    # ---------- 规整与校验 ----------

    def _normalize_storyboard(self, data: Any, *, scene_count: int) -> dict[str, Any]:
        """把模型的自由发挥收敛到组件能渲染的闭合集合里。

        模型经常给出「8.5 秒」「slowZoomIn」「dissolve」这类组件不认识的值，
        与其渲染失败，不如就地纠正——分镜本来就是让模型自由发挥的环节，
        真正不能妥协的是可执行性。
        """
        if not isinstance(data, dict) or not isinstance(data.get("scenes"), list):
            raise AppError(ErrorCode.INTERNAL_ERROR, "分镜生成失败：模型未返回 scenes 数组")

        scenes = [s for s in data["scenes"] if isinstance(s, dict)]
        if not scenes:
            raise AppError(ErrorCode.INTERNAL_ERROR, "分镜生成失败：scenes 为空")

        # 数量对齐：少了就复制最后一镜补齐，多了就截断
        if len(scenes) < scene_count:
            last = scenes[-1]
            while len(scenes) < scene_count:
                scenes.append(dict(last))
        elif len(scenes) > scene_count:
            scenes = scenes[:scene_count]

        normalized: list[dict[str, Any]] = []
        for i, scene in enumerate(scenes, start=1):
            duration = _to_float(scene.get("duration"), self.run_.duration / max(scene_count, 1))
            duration = max(MIN_SHOT, min(MAX_SHOT, duration))
            motion = str(scene.get("motion") or "").strip()
            if motion not in MOTIONS:
                motion = _guess_motion(motion)
            transition = str(scene.get("transition") or "").strip()
            if transition not in TRANSITIONS:
                transition = "fade"
            normalized.append(
                {
                    "index": i,
                    "duration": round(duration, 2),
                    "title": str(scene.get("title") or "")[:24],
                    "caption": str(scene.get("caption") or "")[:40],
                    "image_prompt": str(scene.get("image_prompt") or scene.get("visual") or "")[:600],
                    "motion": motion,
                    "transition": transition,
                }
            )

        # 总时长向目标靠拢：整体缩放，但每镜仍受 MIN_SHOT/MAX_SHOT 约束
        normalized = _fit_total_duration(normalized, self.run_.duration)

        theme = data.get("theme") if isinstance(data.get("theme"), dict) else {}
        return {
            "aspect": self.run_.aspect,
            "fps": 30,
            "style_prefix": str(data.get("style_prefix") or "")[:400],
            "theme": {
                "background": _safe_color(theme.get("background"), DEFAULT_THEME["background"]),
                "accent": _safe_color(theme.get("accent"), DEFAULT_THEME["accent"]),
                "text": _safe_color(theme.get("text"), DEFAULT_THEME["text"]),
            },
            "scenes": normalized,
        }

    # ---------- 工具 ----------

    def _report(self, pct: float, message: str) -> None:
        if self.on_progress:
            self.on_progress(max(0.0, min(float(pct), 99.0)), message)

    def _check(self) -> None:
        if self.check_control:
            self.check_control()

    def _dump(self, name: str, payload: Any) -> None:
        path = self.run_.work_dir / name
        try:
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.warning("写入 %s 失败：%s", name, exc)


# --------------------------------------------------------------------------
# 规整辅助
# --------------------------------------------------------------------------


def _to_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _safe_color(value: Any, default: str) -> str:
    text = str(value or "").strip()
    if len(text) == 7 and text.startswith("#"):
        try:
            int(text[1:], 16)
            return text.upper()
        except ValueError:
            return default
    return default


def _guess_motion(text: str) -> str:
    """把模型自由发挥的运镜词映射到实现的五种。"""
    low = text.lower()
    if "out" in low:
        return "zoomOut"
    if "left" in low:
        return "panLeft"
    if "right" in low:
        return "panRight"
    if "static" in low or "still" in low or "none" in low:
        return "static"
    return "zoomIn"


def _fit_total_duration(scenes: list[dict[str, Any]], target: float) -> list[dict[str, Any]]:
    """整体缩放时长，让总时长贴近目标值。"""
    if not scenes or target <= 0:
        return scenes
    total = sum(s["duration"] for s in scenes)
    if total <= 0:
        return scenes
    ratio = target / total
    # 偏差在 15% 以内就不折腾了
    if 0.85 <= ratio <= 1.15:
        return scenes
    for scene in scenes:
        scene["duration"] = round(max(MIN_SHOT, min(MAX_SHOT, scene["duration"] * ratio)), 2)
    return scenes
