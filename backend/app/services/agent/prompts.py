"""Agent 提示词与产出契约。

三段调用各自只做一件事，避免一次对话既要剧本又要代码导致模型跑偏：

1. **剧本**：把自然语言需求扩写成结构化剧本（分场景的旁白 + 画面描述）
2. **分镜**：把剧本切成可渲染的镜头（时长、字幕、运镜、转场、配图提示词）
3. **配图**：用分镜里的 `image_prompt` 调图片模型（不上模型，直接调用）

风格一致性由 system 里的「视觉圣经」保证：所有镜头的配图都拼同一个
style_prefix，否则逐张生成的图会像拼凑的不同片子。
"""

from __future__ import annotations

import json
from typing import Any

# 运镜与转场是闭合枚举，Remotion 组件只实现这几个，模型不能自由发挥
MOTIONS = ("zoomIn", "zoomOut", "panLeft", "panRight", "static")
TRANSITIONS = ("fade", "slide", "wipe", "none")

SCRIPT_SYSTEM = """你是一位擅长短视频叙事的编剧。你的任务是把用户的一句话需求扩写成可执行的剧本。

严格输出一个 JSON 对象，不要任何解释文字、不要 markdown 代码块。字段：

{
  "title": "作品标题，不超过 20 字",
  "logline": "一句话概括，不超过 40 字",
  "tone": "整体调性，如 冷峻/温暖/悬疑/热血",
  "voice": "旁白人称与语气，如 第二人称、克制",
  "scenes": [
    {
      "index": 1,
      "heading": "场景标题，6 字以内",
      "narration": "这一场的旁白或台词，1~2 句，适合口播",
      "visual": "这一场的画面描述，具体到主体、环境、光线、构图"
    }
  ]
}

要求：
- 场景数量控制在 {scene_count} 个左右，必须覆盖「钩子 → 展开 → 收尾」的节奏
- 第一场必须在前 3 秒抓住注意力，最后一场要有落点或行动号召
- narration 要口语化、短句、有画面感，不要书面语和长从句
- visual 是给分镜师看的，要写清楚能看到什么，不要写心理活动
"""

STORYBOARD_SYSTEM = """你是一位分镜师兼视觉指导。把剧本转换成可被程序渲染的分镜表。

严格输出一个 JSON 对象，不要任何解释文字、不要 markdown 代码块。字段：

{
  "aspect": "{aspect}",
  "fps": 30,
  "style_prefix": "所有配图共用的风格前缀，一段英文，包含 视觉风格/色调/光线/画质词",
  "theme": {
    "background": "#0B0B0F",
    "accent": "#FF5C8A",
    "text": "#FFFFFF"
  },
  "scenes": [
    {
      "index": 1,
      "duration": 4.0,
      "title": "可选的大字标题，没有就填空字符串",
      "caption": "屏幕字幕，不超过 18 个字",
      "image_prompt": "这一镜的画面描述，英文，写清主体/动作/环境/构图/景别",
      "motion": "zoomIn",
      "transition": "fade"
    }
  ]
}

硬性要求：
- scenes 数量与输入剧本一致，顺序不变
- 每镜 duration 在 2.0~6.0 秒，所有 duration 之和必须落在 {min_total}~{max_total} 秒
- motion 只能取 {motions}
- transition 只能取 {transitions}
- theme 的三个颜色必须是合法十六进制色值，且对比度足够（浅底配深字，深底配浅字）
- style_prefix 用英文，且必须是「风格 + 色调 + 光线 + 画质」四要素的组合，
  例如 "cinematic still, teal and orange grade, soft rim light, 35mm, high detail"
- image_prompt 不要重复 style_prefix 里的词，只描述这一镜独有的内容
"""

IMAGE_STYLE_FALLBACK = "cinematic still, high detail, 35mm film"


def build_script_prompt(*, prompt: str, duration: float, style: str | None) -> tuple[str, str]:
    """剧本阶段：自然语言需求 → 结构化剧本。"""
    # 大约每 4.5 秒一场，限制在 3~12 场之间
    scene_count = max(3, min(12, round(duration / 4.5)))
    system = SCRIPT_SYSTEM.replace("{scene_count}", str(scene_count))

    lines = [
        f"需求：{prompt.strip()}",
        f"成片总时长目标：约 {duration:g} 秒",
    ]
    if style:
        lines.append(f"风格倾向：{style.strip()}")
    lines.append(f"请输出约 {scene_count} 个场景的剧本 JSON。")
    return system, "\n".join(lines)


def build_storyboard_prompt(
    *,
    script: dict[str, Any],
    duration: float,
    aspect: str,
) -> tuple[str, str]:
    """分镜阶段：剧本 → 可渲染的分镜表。"""
    min_total = round(duration * 0.75, 1)
    max_total = round(duration * 1.25, 1)
    system = (
        STORYBOARD_SYSTEM
        .replace("{aspect}", aspect)
        .replace("{min_total}", str(min_total))
        .replace("{max_total}", str(max_total))
        .replace("{motions}", " / ".join(MOTIONS))
        .replace("{transitions}", " / ".join(TRANSITIONS))
    )
    user = (
        f"剧本如下（JSON）：\n{json.dumps(script, ensure_ascii=False, indent=2)}\n\n"
        f"目标画幅：{aspect}\n目标总时长：约 {duration:g} 秒\n"
        f"请输出分镜 JSON。"
    )
    return system, user


def compose_image_prompt(style_prefix: str, image_prompt: str, aspect: str) -> str:
    """把统一风格前缀与单镜描述拼成最终的生图提示词。"""
    prefix = (style_prefix or "").strip() or IMAGE_STYLE_FALLBACK
    body = (image_prompt or "").strip()
    ratio = {
        "16:9": "wide 16:9 composition",
        "9:16": "vertical 9:16 composition",
        "1:1": "square 1:1 composition",
        "4:3": "4:3 composition",
    }.get(aspect, "")
    tail = ", ".join(x for x in (ratio, "no text, no watermark, no logo") if x)
    return f"{prefix}. {body}. {tail}".strip()
