"""AI 自动剪辑测试：剪辑决策表的纠偏 + 真实转码链路。

这里的重点不是「模型剪得好不好看」，而是**模型乱写时成片还能不能出来**。
实测模型会给出越界的 in/out、编造不存在的素材编号、让两段引用同一素材的
同一秒、以及 3 秒的转场——这些都不该变成任务失败。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.core.config import config
from app.core.errors import AppError
from app.services.agent.compose import ComposeSpec, compose
from app.services.agent.editing import (
    EditClip,
    EditPlan,
    EditSource,
    build_edit_prompt,
    normalize_plan,
)
from app.services import media

requires_ffmpeg = pytest.mark.skipif(
    not config.resolve_ffmpeg(), reason="本机未安装 ffmpeg，跳过真实转码用例"
)


def _source(mid: int, duration: float = 10.0) -> EditSource:
    return EditSource(
        material_id=mid,
        title=f"素材{mid}",
        duration=duration,
        path=f"/tmp/m{mid}.mp4",
        width=1920,
        height=1080,
    )


# --------------------------------------------------------------------------
# 规整：模型乱写的四种典型
# --------------------------------------------------------------------------


def test_out_of_range_in_out_is_clamped():
    """模型给了超出素材长度的入出点，应夹到合法区间而不是失败。"""
    plan = normalize_plan(
        {"timeline": [{"material_id": 1, "in": 8.0, "out": 30.0}]},
        sources=[_source(1, duration=10.0)],
    )
    clip = plan.clips[0]
    assert 0.0 <= clip.start < clip.end <= 10.0
    assert clip.end - clip.start >= 0.8


def test_bogus_material_id_falls_back():
    """模型编造了不存在的素材编号，应回退到真实素材而不是丢段。"""
    plan = normalize_plan(
        {"timeline": [{"material_id": 999, "in": 0, "out": 2}, {"material_id": -5, "in": 1, "out": 3}]},
        sources=[_source(7), _source(8)],
    )
    assert [c.material_id for c in plan.clips] == [7, 8]


def test_unused_sources_are_appended():
    """用户导入 3 个素材，模型只用 1 个——剩下 2 个要补上，否则用户会觉得白导了。"""
    plan = normalize_plan(
        {"timeline": [{"material_id": 1, "in": 0, "out": 3}]},
        sources=[_source(1), _source(2), _source(3)],
    )
    assert {c.material_id for c in plan.clips} == {1, 2, 3}


def test_overlapping_spans_on_same_source_are_separated():
    """同一素材被切成两段且区间重叠，会让同一秒画面播两遍。"""
    plan = normalize_plan(
        {
            "timeline": [
                {"material_id": 1, "in": 0, "out": 5},
                {"material_id": 1, "in": 2, "out": 7},
            ]
        },
        sources=[_source(1, duration=20.0)],
    )
    assert len(plan.clips) >= 2
    first, second = plan.clips[0], plan.clips[1]
    assert second.end <= first.start or second.start >= first.end, "两段区间不应重叠"


def test_first_transition_forced_to_cut_and_long_ones_trimmed():
    """片头不该有入场转场；转场时长不能超过相邻段的 1/3。"""
    plan = normalize_plan(
        {
            "timeline": [
                {"material_id": 1, "in": 0, "out": 2, "transition": "fade", "transition_duration": 2.0},
                {"material_id": 2, "in": 0, "out": 2, "transition": "dissolve", "transition_duration": 5.0},
            ]
        },
        sources=[_source(1), _source(2)],
    )
    assert plan.clips[0].transition == "cut"
    for clip in plan.clips[1:]:
        assert clip.transition_duration <= clip.duration / 3 + 1e-6


def test_unknown_enum_values_fall_back():
    plan = normalize_plan(
        {
            "timeline": [
                {"material_id": 1, "in": 0, "out": 2, "transition": "star-wipe", "speed": 999},
            ]
        },
        sources=[_source(1)],
    )
    clip = plan.clips[0]
    assert clip.transition == "cut"
    assert 0.25 <= clip.speed <= 4.0


def test_empty_timeline_raises():
    with pytest.raises(AppError):
        normalize_plan({"timeline": []}, sources=[_source(1)])


def test_prompt_lists_every_source_and_lines_up_copy():
    """提示词必须把每个素材都列出来，且分段文案要标明行数。"""
    system, user = build_edit_prompt(
        sources=[_source(1), _source(2), _source(3)],
        copy_text="第一句\n第二句\n第三句",
        style_request="快节奏卡点",
        target_duration=15,
        keep_audio=False,
    )
    for mid in ("material_id=1", "material_id=2", "material_id=3"):
        assert mid in user
    assert "共 3 行" in user
    assert "快节奏卡点" in user
    assert "timeline" in system


# --------------------------------------------------------------------------
# 真实转码
# --------------------------------------------------------------------------


def _make_clip(path: Path, *, size: str, rate: int, duration: float, audio: bool) -> Path:
    exe = config.resolve_ffmpeg()
    assert exe
    args = [
        exe, "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"testsrc2=duration={duration}:size={size}:rate={rate}",
    ]
    if audio:
        args += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}", "-c:a", "aac", "-shortest"]
    args += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(args, check=True, capture_output=True)
    return path


@requires_ffmpeg
def test_compose_handles_mixed_specs_and_silent_source(tmp_path: Path):
    """三种规格混剪（含无音轨素材）应产出一条规格统一的成片。

    这是最容易出问题的地方：分辨率、帧率、SAR 任一不一致，xfade 就会报
    "Input link parameters do not match"。
    """
    a = _make_clip(tmp_path / "a.mp4", size="1280x720", rate=30, duration=2, audio=True)
    b = _make_clip(tmp_path / "b.mp4", size="640x360", rate=25, duration=2, audio=False)

    plan = EditPlan(
        clips=[
            EditClip(index=1, material_id=1, start=0.0, end=1.5, transition="cut", path=str(a)),
            EditClip(
                index=2,
                material_id=2,
                start=0.0,
                end=1.2,
                transition="fade",
                transition_duration=0.4,
                caption="第二段字幕",
                path=str(b),
            ),
        ]
    )

    out = tmp_path / "out.mp4"
    compose(plan, out_file=out, work_dir=tmp_path / "work", spec=ComposeSpec(width=1280, height=720, fps=30))

    assert out.is_file() and out.stat().st_size > 0
    info = media.probe(out)
    assert info["width"] == 1280 and info["height"] == 720
    assert info["has_audio"], "无音轨素材应被补上静音轨"
    # 1.5 + 1.2 - 0.4 转场重叠 = 2.3 秒
    assert abs(float(info["duration"]) - 2.3) < 0.25


@requires_ffmpeg
def test_compose_writes_subtitles_into_frames(tmp_path: Path):
    """字幕要真的烧进像素，而不是只写了个 ass 文件。"""
    a = _make_clip(tmp_path / "a.mp4", size="640x360", rate=30, duration=2, audio=True)
    plan = EditPlan(
        clips=[
            EditClip(
                index=1,
                material_id=1,
                start=0.0,
                end=1.5,
                transition="cut",
                caption="验证字幕",
                path=str(a),
            )
        ]
    )

    out = tmp_path / "out.mp4"
    compose(plan, out_file=out, work_dir=tmp_path / "work", spec=ComposeSpec(width=640, height=360, fps=30))
    assert out.is_file()

    # 抽中间帧做「画面是否有非测试源像素」的粗判：字幕是白字，测试源里没有大面积纯白
    frame = tmp_path / "frame.png"
    exe = config.resolve_ffmpeg()
    subprocess.run(
        [exe, "-y", "-hide_banner", "-loglevel", "error", "-ss", "0.6", "-i", str(out),
         "-frames:v", "1", str(frame)],
        check=True,
        capture_output=True,
    )
    assert frame.is_file() and frame.stat().st_size > 0

    from PIL import Image

    bottom = Image.open(frame).convert("RGB").crop((0, int(360 * 0.72), 640, 360))
    whites = sum(1 for px in bottom.getdata() if min(px) > 235)
    assert whites > 200, "底部应出现字幕的高亮像素"


@requires_ffmpeg
def test_missing_source_file_fails_with_readable_message(tmp_path: Path):
    plan = EditPlan(
        clips=[EditClip(index=1, material_id=1, start=0, end=1, path=str(tmp_path / "nope.mp4"))]
    )
    with pytest.raises(AppError) as exc:
        compose(plan, out_file=tmp_path / "o.mp4", work_dir=tmp_path / "w")
    assert "素材文件不存在" in exc.value.message


# --------------------------------------------------------------------------
# 接口接线
# --------------------------------------------------------------------------


def test_edit_endpoint_rejects_empty_material_list(client):
    """空列表在 schema 层就该被挡住，不该进到业务逻辑里。"""
    r = client.post("/api/v1/agent/edit", json={"material_ids": []})
    assert r.status_code == 422


def test_edit_endpoint_handles_unknown_material(client):
    """素材不存在要给出可读的业务错误，而不是 500。"""
    r = client.post("/api/v1/agent/edit", json={"material_ids": [987654]})
    assert r.status_code != 500
    body = r.json()
    if r.status_code == 200:
        assert body.get("code") != 0


def test_edit_endpoint_registered(client):
    """路由存在且出现在 OpenAPI 里（防止改路由前缀时漏掉）。"""
    spec = client.get("/api/v1/openapi.json").json()
    assert "/api/v1/agent/edit" in spec["paths"]
