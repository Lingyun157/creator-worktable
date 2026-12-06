"""创作工具接口测试（docs/API.md 第十三章）。

测试环境不保证安装 ffmpeg，因此重点验证：
工具可用性探测、依赖缺失时的 50001、参数校验、同步时长统计、参数边界；
涉及真实转码的用例在 ffmpeg 缺失时自动跳过。
"""

from __future__ import annotations

import subprocess
import time

import pytest

from tests.conftest import make_media_file, unwrap

TOOL_KEYS = {
    # 媒体处理
    "convert",
    "trim",
    "extract_audio",
    "compress",
    # 创作效率
    "duration",
    "subtitle",
    "crop_cover",
    # 画质增强（13.10 / 13.11）
    "upscale",
    "interpolate",
    # GPT 二次元图去噪（由 D:\gpt洗图 移植）
    "anime_denoise",
    # 抖音开放 CLI（只读查询）
    "douyin_cli",
    # 逐帧工作台（由 D:\拆帧 移植）
    "frame_studio",
}


def _ffmpeg_path() -> str | None:
    from app.core.config import config

    return config.resolve_ffmpeg()


def _has_ffmpeg() -> bool:
    return _ffmpeg_path() is not None


requires_ffmpeg = pytest.mark.skipif(not _has_ffmpeg(), reason="本机未安装 ffmpeg，跳过真实转码用例")


def _make_real_video(path, *, w=320, h=240, fps=25, seconds=1.0) -> bool:
    """用 ffmpeg 合成一段真实测试视频，供增强类工具使用。"""
    exe = _ffmpeg_path()
    if not exe:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            exe, "-y", "-v", "error",
            "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate={fps}:duration={seconds}",
            "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    return proc.returncode == 0 and path.exists()


def _probe(path) -> dict:
    """直接调用 ffprobe（绕过应用层缓存）。"""
    from app.core.config import config
    import json

    exe = config.resolve_ffprobe()
    if not exe:
        return {}
    proc = subprocess.run(
        [exe, "-v", "quiet", "-print_format", "json", "-show_streams", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
    )
    if proc.returncode != 0:
        return {}
    streams = json.loads(proc.stdout or "{}").get("streams") or []
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    return {"width": video.get("width"), "height": video.get("height"), "fps": video.get("r_frame_rate")}


def _wait_tool_task(client, task_id: str, timeout: float = 180.0) -> dict:
    deadline = time.time() + timeout
    last = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.4)
    raise AssertionError(f"工具任务 {task_id} 超时：{last}")


def _import_sample(client, tmp_root, name="工具素材.mp4", content=b"tool-sample"):
    src = make_media_file(tmp_root / "tools", name, content)
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(src)], "mode": "copy", "tags": [], "skip_duplicate": False},
    )
    assert resp.status_code == 202
    task_id = unwrap(resp)["task_ids"][0]
    for _ in range(80):
        task = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if task["status"] in {"success", "failed"}:
            break
        time.sleep(0.15)
    items = unwrap(client.get("/api/v1/materials", params={"keyword": src.stem, "page_size": 5}))["items"]
    assert items, f"素材未入库：{name}"
    return items[0]


def test_tool_list_structure(client):
    data = unwrap(client.get("/api/v1/tools"))
    assert isinstance(data["ffmpeg_available"], bool)
    keys = {t["key"] for t in data["tools"]}
    assert keys == TOOL_KEYS
    for tool in data["tools"]:
        assert {"key", "name", "description", "available", "requires", "missing_deps", "endpoint"} <= set(tool)
        # 不可用时必须列出缺失依赖，供前端引导用户配置
        assert tool["available"] == (not tool["missing_deps"])


def test_convert_requires_ffmpeg(client, tmp_root):
    material = _import_sample(client, tmp_root, "转换素材.mp4", b"convert-sample")
    resp = client.post(
        "/api/v1/tools/convert",
        json={"material_ids": [material["id"]], "container": "mp4", "video_codec": "copy"},
    )
    tools = unwrap(client.get("/api/v1/tools"))
    if tools["ffmpeg_available"]:
        assert resp.status_code == 202
    else:
        assert resp.status_code == 409
        assert resp.json()["code"] == 50001
        assert "ffmpeg" in resp.json()["message"]


def test_convert_validation(client):
    assert client.post("/api/v1/tools/convert", json={"material_ids": [], "container": "mp4"}).status_code == 422
    assert client.post("/api/v1/tools/convert", json={"material_ids": [1], "crf": 99, "container": "mp4"}).status_code == 422


def test_trim_invalid_range(client, tmp_root):
    material = _import_sample(client, tmp_root, "截取素材.mp4", b"trim-sample")
    resp = client.post(
        "/api/v1/tools/trim",
        json={"material_id": material["id"], "start": 10.0, "end": 5.0},
    )
    assert resp.status_code == 400
    assert resp.json()["code"] == 50003


def test_trim_missing_material(client):
    resp = client.post("/api/v1/tools/trim", json={"material_id": 999999, "start": 0, "end": 5})
    assert resp.status_code == 404
    assert resp.json()["code"] == 40001


def test_extract_audio_endpoint(client, tmp_root):
    material = _import_sample(client, tmp_root, "分离素材.mp4", b"audio-sample")
    resp = client.post(
        "/api/v1/tools/extract-audio",
        json={"material_ids": [material["id"]], "format": "mp3", "bitrate": "192k"},
    )
    tools = unwrap(client.get("/api/v1/tools"))
    if tools["ffmpeg_available"]:
        assert resp.status_code == 202
        assert unwrap(resp)["total"] == 1
    else:
        assert resp.status_code == 409
        assert resp.json()["code"] == 50001


def test_compress_requires_target_size(client):
    resp = client.post("/api/v1/tools/compress", json={"material_ids": [1], "mode": "target_size"})
    assert resp.status_code == 422


def test_subtitle_dependency_gate(client, tmp_root):
    """字幕提取的依赖与模型就绪度校验。

    测试环境通过 `WORKTABLE_ALLOW_MODEL_DOWNLOAD=false` 禁止按需下载模型，
    因此模型未缓存时必须**快速**返回 50001，而不是发起一次数十分钟的下载。
    这正是本用例要锁定的行为——曾经它让整套测试跑了 43 分钟。
    """
    material = _import_sample(client, tmp_root, "字幕素材.mp4", b"subtitle-sample")
    started = time.time()
    resp = client.post("/api/v1/tools/subtitle", json={"material_id": material["id"], "language": "zh"})
    elapsed = time.time() - started

    tools = unwrap(client.get("/api/v1/tools"))
    subtitle_tool = next(t for t in tools["tools"] if t["key"] == "subtitle")

    if not subtitle_tool["available"]:
        assert resp.status_code == 409
        assert resp.json()["code"] == 50001
        assert subtitle_tool["missing_deps"]
    elif resp.status_code == 409:
        # 依赖齐全但模型未就绪/模型源不可达 → 50001 + 「模型」相关引导
        assert resp.json()["code"] == 50001
        assert "模型" in resp.json()["message"]
        assert elapsed < 20, f"模型未就绪时不应长时间阻塞（耗时 {elapsed:.1f}s）"
    else:
        # 模型已缓存：允许提交，但立即取消，单元测试不做真实识别
        assert resp.status_code == 202
        task_id = unwrap(resp)["task_ids"][0]
        client.post(f"/api/v1/tasks/{task_id}/cancel")


def test_crop_cover_requires_source(client):
    resp = client.post("/api/v1/tools/crop-cover", json={"ratio": "16:9"})
    assert resp.status_code == 422


def test_crop_cover_on_image(client, tmp_root):
    """图片裁剪仅依赖 Pillow，与 ffmpeg 无关。"""
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        return  # 未安装 Pillow 时跳过

    from PIL import Image

    image_path = tmp_root / "crop" / "cover.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1920, 1080), (30, 120, 200)).save(image_path)

    resp = client.post(
        "/api/v1/tools/crop-cover",
        json={
            "image_path": str(image_path),
            "ratio": "9:16",
            "mode": "cover",
            "format": "jpg",
            "add_to_library": True,
        },
    )
    if resp.status_code != 202:
        assert resp.json()["code"] == 50001
        return

    task_id = unwrap(resp)["task_ids"][0]
    for _ in range(80):
        task = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if task["status"] in {"success", "failed"}:
            break
        time.sleep(0.2)
    assert task["status"] == "success", task
    assert task["result"]["output_paths"]

    from pathlib import Path

    out = Path(task["result"]["output_paths"][0])
    assert out.exists()
    with Image.open(out) as img:
        assert img.height > img.width  # 9:16 竖版


def test_duration_sync(client, tmp_root):
    material = _import_sample(client, tmp_root, "时长素材.mp4", b"duration-sample")
    data = unwrap(
        client.post("/api/v1/tools/duration", json={"material_ids": [material["id"], 999999], "refresh": False})
    )
    assert data["items"][0]["ok"] is True
    assert data["items"][0]["material_id"] == material["id"]
    assert data["items"][1]["ok"] is False
    assert data["items"][1]["error"]
    assert data["total_size"] >= 0


def test_tool_output_endpoint(client, tmp_root):
    material = _import_sample(client, tmp_root, "产出素材.mp4", b"output-sample")
    resp = client.post(
        "/api/v1/tools/convert",
        json={"material_ids": [material["id"]], "container": "mp4"},
    )
    if resp.status_code != 202:
        return  # 无 ffmpeg 时跳过
    task_id = unwrap(resp)["task_ids"][0]
    for _ in range(200):
        task = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if task["status"] in {"success", "failed"}:
            break
        time.sleep(0.2)
    output = unwrap(client.get(f"/api/v1/tools/tasks/{task_id}/output"))
    assert output["task_id"] == task_id
    assert isinstance(output["output_paths"], list)


# ==========================================================================
# 画质增强：视频超分（13.10）与视频补帧（13.11）
# ==========================================================================


def _import_real_video(client, tmp_root, name: str, **kwargs) -> dict:
    """合成真实视频并导入素材库，返回素材 dict。"""
    path = tmp_root / "enhance" / name
    assert _make_real_video(path, **kwargs), "测试视频合成失败"
    resp = client.post(
        "/api/v1/materials/import",
        json={"paths": [str(path)], "mode": "copy", "tags": [], "skip_duplicate": False},
    )
    assert resp.status_code == 202
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0], timeout=120)
    assert task["status"] == "success"
    items = unwrap(client.get("/api/v1/materials", params={"keyword": path.stem, "page_size": 5}))["items"]
    assert items, "合成视频未入库"
    return items[0]


def test_enhance_tools_are_listed(client):
    data = unwrap(client.get("/api/v1/tools"))
    by_key = {t["key"]: t for t in data["tools"]}
    assert "upscale" in by_key and "interpolate" in by_key
    assert by_key["upscale"]["group"] == "enhance"
    assert by_key["interpolate"]["group"] == "enhance"
    assert by_key["upscale"]["endpoint"].endswith("/tools/upscale")
    assert by_key["interpolate"]["endpoint"].endswith("/tools/interpolate")


def test_upscale_validation(client, tmp_root):
    """参数校验与 AI 引擎未配置时的降级提示。"""
    # 倍率越界
    assert client.post("/api/v1/tools/upscale", json={"material_ids": [1], "scale": 9}).status_code == 422
    # 空列表
    assert client.post("/api/v1/tools/upscale", json={"material_ids": []}).status_code == 422

    # engine=ai 但未配置外部程序 → 50001
    resp = client.post("/api/v1/tools/upscale", json={"material_ids": [1], "engine": "ai"})
    if resp.status_code == 409:
        assert resp.json()["code"] == 50001
        assert "配置" in resp.json()["message"] or "路径" in resp.json()["message"]


def test_interpolate_validation(client):
    # target_fps 模式缺少 target_fps
    resp = client.post("/api/v1/tools/interpolate", json={"material_ids": [1], "mode": "target_fps"})
    assert resp.status_code == 422
    assert resp.json()["code"] == 10001
    # 目标帧率越界
    assert client.post(
        "/api/v1/tools/interpolate", json={"material_ids": [1], "mode": "target_fps", "target_fps": 999}
    ).status_code == 422
    # 未知素材
    resp = client.post("/api/v1/tools/interpolate", json={"material_ids": [999999]})
    assert resp.status_code == 404
    assert resp.json()["code"] == 40001


@requires_ffmpeg
def test_upscale_by_scale_factor_produces_larger_resolution(client, tmp_root):
    material = _import_real_video(client, tmp_root, "超分源.mp4", w=320, h=240, fps=25, seconds=1.0)
    before = _probe(material["file_path"])
    assert before.get("width") == 320, before

    resp = client.post(
        "/api/v1/tools/upscale",
        json={"material_ids": [material["id"]], "scale": 2, "engine": "ffmpeg", "add_to_library": True},
    )
    assert resp.status_code == 202, resp.text
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0])
    assert task["status"] == "success", task.get("error_message")

    paths = task["result"]["output_paths"]
    assert paths
    after = _probe(paths[0])
    assert after.get("width") == 640, after
    assert after.get("height") == 480, after
    assert task["result"]["material_ids"], "产物应自动入素材库"


@requires_ffmpeg
def test_upscale_to_target_resolution(client, tmp_root):
    material = _import_real_video(client, tmp_root, "超分到720p源.mp4", w=320, h=240, fps=25, seconds=1.0)
    resp = client.post(
        "/api/v1/tools/upscale",
        json={"material_ids": [material["id"]], "target_resolution": "720p", "engine": "ffmpeg"},
    )
    assert resp.status_code == 202
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0])
    assert task["status"] == "success", task.get("error_message")
    after = _probe(task["result"]["output_paths"][0])
    assert after.get("width") == 1280 and after.get("height") == 720, after


@requires_ffmpeg
def test_interpolate_by_multiplier_doubles_fps(client, tmp_root):
    material = _import_real_video(client, tmp_root, "补帧源.mp4", w=320, h=240, fps=25, seconds=1.0)
    resp = client.post(
        "/api/v1/tools/interpolate",
        json={"material_ids": [material["id"]], "mode": "multiplier", "multiplier": 2, "engine": "ffmpeg"},
    )
    assert resp.status_code == 202
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0])
    assert task["status"] == "success", task.get("error_message")
    after = _probe(task["result"]["output_paths"][0])
    num, _, den = str(after.get("fps") or "0/1").partition("/")
    assert int(num) / max(int(den or 1), 1) == 50, after


@requires_ffmpeg
def test_interpolate_to_target_fps(client, tmp_root):
    material = _import_real_video(client, tmp_root, "补帧到120源.mp4", w=320, h=240, fps=30, seconds=1.0)
    resp = client.post(
        "/api/v1/tools/interpolate",
        json={"material_ids": [material["id"]], "mode": "target_fps", "target_fps": 120, "engine": "ffmpeg"},
    )
    assert resp.status_code == 202
    task = _wait_tool_task(client, unwrap(resp)["task_ids"][0])
    assert task["status"] == "success", task.get("error_message")
    after = _probe(task["result"]["output_paths"][0])
    num, _, den = str(after.get("fps") or "0/1").partition("/")
    assert int(num) / max(int(den or 1), 1) == 120, after


def test_interpolate_filter_defaults_are_the_fast_profile():
    """补帧默认参数必须是「均衡」档——旧默认 mci+aobmc+bidir+vsbmc=1 实测慢一倍。

    实测 1080P30→60（2s）：最高质量组合 39.3s，均衡组合 19.4s，blend 0.96s。
    """
    from app.services.media import build_interpolate_filter

    default = build_interpolate_filter(60)
    assert "mi_mode=mci" in default
    assert "mc_mode=obmc" in default
    assert "me_mode=bilat" in default
    assert "vsbmc=0" in default
    assert "search_param=16" in default

    heavy = build_interpolate_filter(60, mc_mode="aobmc", me_mode="bidir", vsbmc=True, search_param=32)
    assert "mc_mode=aobmc" in heavy and "vsbmc=1" in heavy and "search_param=32" in heavy


def test_interpolate_filter_dup_uses_plain_fps():
    """mi_mode=dup 只复制帧，不该走 minterpolate（快 40 倍）。"""
    from app.services.media import build_interpolate_args, build_interpolate_filter

    assert build_interpolate_filter(60, mi_mode="dup") == "fps=60"
    args = build_interpolate_args(__import__("pathlib").Path("a.mp4"), __import__("pathlib").Path("b.mp4"),
                                  target_fps=50, mi_mode="dup")
    assert args[args.index("-vf") + 1] == "fps=50"


def test_interpolate_estimate_reflects_real_cost():
    """预计耗时不能再用 2 倍片长糊弄（实测 15~30 倍），否则用户以为卡死。

    `_interpolate_factor` 现在是「相对均衡档的参数重负担倍率」（均衡档 = 1.0），
    绝对耗时由 `_estimate_interpolate_seconds` 结合帧率/分辨率/并行段数算出。
    """
    from app.services.enhance_service import EnhanceService

    assert EnhanceService._interpolate_factor({"mi_mode": "mci"}) == 1.0
    assert EnhanceService._interpolate_factor({"mi_mode": "mci", "vsbmc": True}) > 1.0
    assert EnhanceService._interpolate_factor({"mi_mode": "mci", "mc_mode": "aobmc"}) > 1.0
    assert EnhanceService._interpolate_factor({"mi_mode": "blend"}) < 1.0
    assert EnhanceService._interpolate_factor({"mi_mode": "dup"}) < 0.1
