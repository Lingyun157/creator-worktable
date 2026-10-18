"""项目自检脚本：逐模块验证后端功能是否正常。

用法（在 backend 目录下执行）：

    python scripts/selfcheck.py                # 完整自检，结束后清理临时目录
    python scripts/selfcheck.py --keep         # 保留临时数据目录便于排查
    python scripts/selfcheck.py --report out.md# 额外输出 Markdown 报告

特点：
- 在临时目录中运行，**不触碰**真实 data/ 与素材库（通过 WORKTABLE_* 环境变量注入）；
- 强制 `WORKTABLE_MOCK_MODE=1`，解析/下载走模拟通道，不产生真实网络下载；
- 需要 ffmpeg 时用 ffmpeg 现场合成真实测试素材，保证工具链是「真跑」而不是空调用；
- 不仅校验接口返回，还等待异步任务结束并校验产出文件是否真实生成。

退出码：0 全部通过；1 存在 FAIL。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

TMP = Path(tempfile.mkdtemp(prefix="worktable_selfcheck_"))
os.environ["WORKTABLE_DATA_DIR"] = str(TMP / "data")
os.environ["WORKTABLE_DEFAULT_DOWNLOAD_DIR"] = str(TMP / "lib")
os.environ["WORKTABLE_TASK_BROKER"] = "inline"
os.environ["WORKTABLE_MOCK_MODE"] = "1"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import config  # noqa: E402
from app.main import app  # noqa: E402
from app.services import media as media_service  # noqa: E402

V1 = "/api/v1"
RESULTS: list[tuple[str, str, str, str]] = []
SKIPPED: list[str] = []
# 这些业务码属于「环境条件不满足」而非缺陷
ENV_CODES = {50001, 70002, 40002}


def record(module: str, label: str, status: int, code, message: str, expect_ok: bool = True) -> str:
    if code == 0 and status in (200, 201, 202, 204):
        verdict = "PASS"
    elif code in ENV_CODES:
        verdict = "SKIP"
    elif code != 0 and not expect_ok:
        verdict = "PASS*"
    else:
        verdict = "FAIL"
    detail = f"HTTP={status} code={code}"
    if message and message != "ok":
        detail += f" · {str(message)[:90]}"
    RESULTS.append((module, label, verdict, detail))
    return verdict


def call(client, module, method, path, *, expect_ok=True, body=None, params=None, raw=False):
    resp = client.request(method, path, json=body, params=params)
    if raw:
        RESULTS.append((module, f"{method} {path}", "INFO", f"HTTP={resp.status_code} {len(resp.content)} bytes"))
        return resp
    try:
        payload = resp.json()
    except Exception:  # noqa: BLE001
        record(module, f"{method} {path}", resp.status_code, -1, resp.text[:80], expect_ok)
        return None
    record(module, f"{method} {path}", resp.status_code, payload.get("code"), payload.get("message"), expect_ok)
    return payload.get("data")


def wait_task(client, task_id: str, timeout: float = 120.0) -> dict:
    deadline = time.time() + timeout
    data: dict = {}
    while time.time() < deadline:
        resp = client.get(f"{V1}/tasks/{task_id}")
        data = (resp.json().get("data") or {}) if resp.status_code == 200 else {}
        if data.get("status") in {"success", "failed", "canceled"}:
            break
        time.sleep(0.3)
    return data


def check(module: str, label: str, ok: bool, detail: str) -> None:
    RESULTS.append((module, label, "PASS" if ok else "FAIL", detail))


def call_silent(client, path: str) -> dict | None:
    """只取数据、不记入自检结果（用于查询辅助信息）。"""
    try:
        resp = client.get(path)
        if resp.status_code != 200:
            return None
        return resp.json().get("data")
    except Exception:  # noqa: BLE001
        return None


def make_fixtures(root: Path) -> None:
    """用 ffmpeg 合成真实测试素材（含音视频轨 + 一张图 + 一个不支持的文件）。"""
    root.mkdir(parents=True, exist_ok=True)
    ffmpeg = config.resolve_ffmpeg()
    if not ffmpeg:
        SKIPPED.append("ffmpeg 不存在，无法合成测试素材，工具链相关检查降级")
        (root / "note.txt").write_text("unsupported", encoding="utf-8")
        return
    cmd = [
        ffmpeg, "-y", "-v", "error",
        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=25:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-shortest", str(root / "clip_a.mp4"),
    ]
    subprocess.run(cmd, check=False, capture_output=True)
    if (root / "clip_a.mp4").exists():
        shutil.copy2(root / "clip_a.mp4", root / "clip_dup.mp4")  # 同内容 → 同指纹
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "smptebars=size=640x360:rate=30:duration=2",
         "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(root / "clip_b.mp4")],
        check=False, capture_output=True,
    )
    subprocess.run(
        [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:duration=1",
         "-frames:v", "1", str(root / "cover.png")],
        check=False, capture_output=True,
    )
    (root / "note.txt").write_text("unsupported", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="创作者多功能工作台 · 后端自检")
    parser.add_argument("--keep", action="store_true", help="保留临时目录")
    parser.add_argument("--report", type=str, default=None, help="输出 Markdown 报告路径")
    parser.add_argument("--full", action="store_true", help="包含耗时/联网检查（如 whisper 字幕模型下载）")
    args = parser.parse_args()

    fixture = TMP / "fixture"
    make_fixtures(fixture)
    print(f"临时目录：{TMP}")
    print(f"测试素材：{[(p.name, p.stat().st_size) for p in sorted(fixture.iterdir())]}")

    tool_task_ids: list[tuple[str, str]] = []  # (工具名, task_id)

    with TestClient(app) as client:
        # ---------------- 1. 系统与合规 ----------------
        health = call(client, "系统", "GET", f"{V1}/system/health")
        if health:
            deps = {d["key"]: d for d in health["dependencies"]}
            print(f"  依赖：{[(k, v['available'], v['version']) for k, v in deps.items()]}")
            print(f"  status={health['status']} mock_mode={health['mock_mode']} broker={health['task_broker']}")
            check("系统", "health 结构完整", set(health) >= {"status", "version", "uptime", "mock_mode", "dependencies", "task_broker", "db"}, f"keys={sorted(health)}")
        call(client, "系统", "GET", f"{V1}/system/version")
        call(client, "系统", "GET", f"{V1}/system/check-update")
        call(client, "系统", "GET", f"{V1}/system/disclaimer")
        call(client, "系统", "POST", f"{V1}/system/disclaimer/accept", body={"version": "1.0", "accepted": True})
        dis = call(client, "系统", "GET", f"{V1}/system/disclaimer")
        check("系统", "免责声明已持久化", bool((dis or {}).get("accepted")), f"accepted={dis.get('accepted') if dis else None}")
        call(client, "系统", "GET", "/api/v1/openapi.json", raw=True)
        SKIPPED.append("POST /system/pick-path（会弹出系统原生对话框，需人工交互）")

        # ---------------- 2. 链接解析 ----------------
        call(client, "解析", "GET", f"{V1}/parse/platforms")
        parsed = call(client, "解析", "POST", f"{V1}/parse", body={"url": "https://www.bilibili.com/video/BV1xx411c7mD"})
        if parsed:
            print(f"  解析：{parsed.get('title')} mock={parsed.get('is_mock')} items={len(parsed.get('items', []))}")
            check("解析", "解析结果结构完整", {"platform", "content_id", "title", "items", "qualities" if False else "content_type"} <= set(parsed), f"keys={sorted(parsed)[:8]}")
        call(client, "解析", "POST", f"{V1}/parse/batch", body={"urls": [
            "https://www.bilibili.com/video/BV1xx411c7mD", "https://v.douyin.com/abcdefg/"]})
        call(client, "解析", "POST", f"{V1}/parse", body={"url": "bad"}, expect_ok=False)
        call(client, "解析", "POST", f"{V1}/parse", body={"url": "https://example.com/not-supported-1234"}, expect_ok=False)

        # ---------------- 3. 下载 ----------------
        dl = call(client, "下载", "POST", f"{V1}/downloads", body={
            "url": "https://www.bilibili.com/video/BV1xx411c7mD",
            "media_type": "video", "quality": "1080p", "tags": ["自检"]})
        task_id = (dl or {}).get("task_ids", [None])[0]
        if task_id:
            t = wait_task(client, task_id)
            print(f"  下载任务：{t.get('status')}")
            check("下载", "下载任务可结束", t.get("status") in {"success", "failed"}, f"status={t.get('status')}")
        call(client, "下载", "POST", f"{V1}/downloads/batch", body={"items": [
            {"url": "https://www.bilibili.com/video/BV1xx411c7mE", "media_type": "audio", "quality": "audio_only"}]})
        dls = call(client, "下载", "GET", f"{V1}/downloads", params={"page": 1, "page_size": 10})
        call(client, "下载", "GET", f"{V1}/downloads/summary")
        rec = ((dls or {}).get("items") or [{}])[0]
        if rec.get("id"):
            call(client, "下载", "GET", f"{V1}/downloads/{rec['id']}")
            call(client, "下载", "POST", f"{V1}/downloads/{rec['id']}/retry")
            call(client, "下载", "POST", f"{V1}/downloads/{rec['id']}/add-to-library")
        call(client, "下载", "GET", f"{V1}/downloads/999999", expect_ok=False)
        SKIPPED.append("POST /downloads/{id}/open-folder（会弹出资源管理器）")

        # ---------------- 4. 素材库 ----------------
        scan = call(client, "素材", "POST", f"{V1}/materials/scan-dir", body={"path": str(fixture), "recursive": True})
        if scan:
            print(f"  扫描：共 {scan.get('total_files')} 支持 {scan.get('supported')} 不支持 {scan.get('unsupported')}")
            check("素材", "目录扫描识别不支持文件", scan.get("unsupported", 0) >= 1, f"unsupported={scan.get('unsupported')}")
        imp = call(client, "素材", "POST", f"{V1}/materials/import", body={
            "paths": [str(fixture)], "recursive": True, "mode": "copy", "tags": ["自检", "导入"],
            "skip_duplicate": False})
        for imp_task in (imp or {}).get("task_ids", []):
            it = wait_task(client, imp_task)
            check("素材", "导入任务成功", it.get("status") == "success", f"status={it.get('status')} err={it.get('error_message')}")
        mats = call(client, "素材", "GET", f"{V1}/materials", params={"page": 1, "page_size": 50})
        items = (mats or {}).get("items", [])
        videos = [m for m in items if m["media_type"] == "video"]
        images = [m for m in items if m["media_type"] == "image"]
        print(f"  素材：{[(m['id'], m['media_type'], m['status'], m['duration']) for m in items]}")
        check("素材", "导入后素材入库", len(items) >= 4, f"count={len(items)}")
        check("素材", "ffprobe 解析出时长", any((m.get("duration") or 0) > 0 for m in videos),
              f"durations={[m.get('duration') for m in videos]}")
        call(client, "素材", "GET", f"{V1}/materials/stats")
        call(client, "素材", "GET", f"{V1}/materials/authors")
        call(client, "素材", "POST", f"{V1}/materials/verify", body={"ids": []})
        if videos:
            mid = videos[0]["id"]
            call(client, "素材", "GET", f"{V1}/materials/{mid}")
            call(client, "素材", "PATCH", f"{V1}/materials/{mid}", body={"title": "自检改名", "notes": "selfcheck"})
            call(client, "素材", "GET", f"{V1}/materials/{mid}/path")
            st = call(client, "素材", "GET", f"{V1}/materials/{mid}/stream", raw=True)
            check("素材", "stream 返回真实字节", st is not None and len(st.content) > 0, f"{len(st.content) if st else 0} bytes")
            call(client, "素材", "GET", f"{V1}/materials/{mid}/thumbnail", raw=True)
            call(client, "素材", "POST", f"{V1}/materials/{mid}/copy-path")
            call(client, "素材", "POST", f"{V1}/materials/{mid}/export-to-editor", body={"target": "premiere"})
            call(client, "素材", "POST", f"{V1}/materials/batch", body={"ids": [mid], "action": "add_tags", "tag_ids": None})
        call(client, "素材", "GET", f"{V1}/materials/999999", expect_ok=False)
        SKIPPED.append("POST /materials/{id}/open-folder（会弹出资源管理器）")

        # ---------------- 5. 查重 ----------------
        scan_task = call(client, "查重", "POST", f"{V1}/materials/duplicates/scan", body={"scope": "all"})
        if (scan_task or {}).get("task_id"):
            sr = wait_task(client, scan_task["task_id"])
            print(f"  查重任务：{sr.get('status')} result={json.dumps(sr.get('result'), ensure_ascii=False)}")
            check("查重", "查重任务成功", sr.get("status") == "success", f"status={sr.get('status')}")
        dups = call(client, "查重", "GET", f"{V1}/materials/duplicates", params={"page": 1, "page_size": 20})
        print(f"  重复组：{(dups or {}).get('total')} 浪费 {(dups or {}).get('total_wasted_bytes')} 字节")
        check("查重", "识别出重复素材组", (dups or {}).get("total", 0) >= 1, f"total={(dups or {}).get('total')}")
        call(client, "查重", "POST", f"{V1}/materials/dedup/clean", body={"dry_run": True})
        group = ((dups or {}).get("items") or [None])[0]
        if group and len(group.get("materials", [])) >= 2:
            ids = [m["id"] for m in group["materials"]]
            mg = call(client, "查重", "POST", f"{V1}/materials/duplicates/merge", body={
                "keep_id": ids[0], "remove_ids": ids[1:], "delete_files": False})
            check("查重", "合并重复素材", (mg or {}).get("removed_count", 0) >= 1, f"removed={(mg or {}).get('removed_count')}")

        # ---------------- 6. 分类 / 标签 ----------------
        cats = call(client, "分类", "GET", f"{V1}/categories")
        if cats:
            check("分类", "内置分类齐全", cats.get("total") == 7, f"total={cats.get('total')}")
            check("分类", "虚拟根标记存在", any(c.get("is_virtual") for c in cats.get("items", [])), "is_virtual")
        bili = [c for c in (cats or {}).get("items", []) if c.get("slug") == "bilibili-video"]
        child = call(client, "分类", "POST", f"{V1}/categories", body={"name": "自检分类", "parent_id": (bili[0]["id"] if bili else None)})
        if child:
            call(client, "分类", "GET", f"{V1}/categories/{child['id']}")
            call(client, "分类", "PUT", f"{V1}/categories/{child['id']}", body={"name": "自检分类2", "color": "#00FF00"})
            call(client, "分类", "POST", f"{V1}/categories/reorder", body={"items": [{"id": child["id"], "parent_id": None, "sort_order": 99}]})
            call(client, "分类", "DELETE", f"{V1}/categories/{child['id']}")
        call(client, "分类", "GET", f"{V1}/categories/999999", expect_ok=False)
        tag = call(client, "标签", "POST", f"{V1}/tags", body={"name": "自检标签", "color": "#123456"})
        call(client, "标签", "POST", f"{V1}/tags", body={"name": "自检标签"}, expect_ok=False)
        call(client, "标签", "GET", f"{V1}/tags", params={"page": 1, "page_size": 20, "sort": "usage"})
        call(client, "标签", "GET", f"{V1}/tags/hot", params={"limit": 5})
        if tag:
            call(client, "标签", "PUT", f"{V1}/tags/{tag['id']}", body={"color": "#654321"})
            call(client, "标签", "DELETE", f"{V1}/tags/{tag['id']}")

        # ---------------- 7. 创作工具（提交 + 结果校验）----------------
        tools = call(client, "工具", "GET", f"{V1}/tools")
        if tools:
            print(f"  ffmpeg_available={tools.get('ffmpeg_available')} 工具数={len(tools.get('tools', []))} 引擎={tools.get('enhance_engines')}")
            check("工具", "工具清单返回 9 项", len(tools.get("tools", [])) >= 9, f"count={len(tools.get('tools', []))}")
            check("工具", "超分/补帧已登记",
                  {t["key"] for t in tools.get("tools", [])} >= {"upscale", "interpolate"},
                  f"keys={[t['key'] for t in tools.get('tools', [])]}")
            check("工具", "增强引擎探测字段存在", "enhance_engines" in tools, f"{tools.get('enhance_engines')}")
        # 前面的查重合并会真实删除素材，这里重新取一次实时列表，避免用到已删除的 id
        fresh = call(client, "素材", "GET", f"{V1}/materials", params={"page": 1, "page_size": 50})
        fresh_items = (fresh or {}).get("items", [])
        videos = [m for m in fresh_items if m["media_type"] == "video"]
        images = [m for m in fresh_items if m["media_type"] == "image"]
        check("素材", "分类归档到「自用素材」",
              all(m.get("category_name") == "自用素材" for m in fresh_items if m.get("platform") == "local"),
              f"分类={sorted({m.get('category_name') for m in fresh_items})}")
        check("素材", "落盘目录正确",
              all("工具产出" not in (m.get("file_path") or "") for m in fresh_items),
              f"paths={[Path(m['file_path']).parent.name for m in fresh_items[:4]]}")
        if videos:
            mid = videos[0]["id"]
            submits = [
                ("格式转换", "/tools/convert", {"material_ids": [mid], "container": "mkv", "add_to_library": True}),
                ("片段截取", "/tools/trim", {"material_id": mid, "start": 0.2, "end": 1.2, "add_to_library": True}),
                ("音视频分离", "/tools/extract-audio", {"material_ids": [mid], "format": "mp3", "add_to_library": True}),
                ("画质压缩", "/tools/compress", {"material_ids": [mid], "mode": "crf", "crf": 30, "add_to_library": True}),
                ("视频超分", "/tools/upscale", {"material_ids": [mid], "scale": 2, "preset": "ultrafast", "add_to_library": True}),
                ("视频补帧", "/tools/interpolate", {"material_ids": [mid], "multiplier": 2, "preset": "ultrafast", "add_to_library": True}),
            ]
            for name, path, body in submits:
                data = call(client, "工具", "POST", f"{V1}{path}", body=body)
                for tid in (data or {}).get("task_ids", []):
                    tool_task_ids.append((name, tid))
            dur = call(client, "工具", "POST", f"{V1}/tools/duration", body={"material_ids": [mid]})
            check("工具", "时长统计有结果", bool((dur or {}).get("items")), f"items={len((dur or {}).get('items', []))}")
            # 超分 / 补帧的参数解析与异常路径
            up = call(client, "工具", "POST", f"{V1}/tools/upscale", body={
                "material_ids": [mid], "target_resolution": "1080p", "preset": "ultrafast", "add_to_library": False})
            for tid in (up or {}).get("task_ids", []):
                tool_task_ids.append(("视频超分(1080p)", tid))
            ip = call(client, "工具", "POST", f"{V1}/tools/interpolate", body={
                "material_ids": [mid], "mode": "target_fps", "target_fps": 120, "preset": "ultrafast", "add_to_library": False})
            for tid in (ip or {}).get("task_ids", []):
                tool_task_ids.append(("视频补帧(120fps)", tid))
            call(client, "工具", "POST", f"{V1}/tools/upscale", body={"material_ids": [mid], "engine": "ai"}, expect_ok=False)
            call(client, "工具", "POST", f"{V1}/tools/upscale", body={"material_ids": [mid], "target_resolution": "8k"}, expect_ok=False)
            call(client, "工具", "POST", f"{V1}/tools/interpolate", body={"material_ids": [mid], "mode": "target_fps"}, expect_ok=False)
        cover_src = (images[0]["id"] if images else (videos[0]["id"] if videos else None))
        if cover_src:
            data = call(client, "工具", "POST", f"{V1}/tools/crop-cover", body={
                "material_id": cover_src, "ratio": "16:9", "timestamp": 0.5, "add_to_library": True})
            for tid in (data or {}).get("task_ids", []):
                tool_task_ids.append(("封面裁剪", tid))
        if videos:
            if args.full:
                sub = call(client, "工具", "POST", f"{V1}/tools/subtitle", body={"material_id": videos[0]["id"]})
                for tid in (sub or {}).get("task_ids", []):
                    tool_task_ids.append(("字幕提取", tid))
            else:
                SKIPPED.append("POST /tools/subtitle（faster-whisper 需下载模型，用 --full 实测）")
        call(client, "工具", "GET", f"{V1}/tools/tasks/tsk_notexist/output", expect_ok=False)

        # 汇总工具任务结果
        for name, tid in tool_task_ids:
            res = wait_task(client, tid)
            outputs = ((res.get("result") or {}).get("output_paths") or [])
            exists = [str(p) for p in outputs if Path(p).exists()]
            size = sum(Path(p).stat().st_size for p in exists)
            status = res.get("status")
            if status == "success" and exists:
                detail = f"{len(exists)} 个文件 / {size} 字节"
                info = media_service.probe(exists[0]) if exists else {}
                # 期望值按「该任务的源素材」推算，避免依赖具体素材顺序
                src_info: dict = {}
                src_id = res.get("material_id")
                if src_id:
                    src_mat = call_silent(client, f"{V1}/materials/{src_id}")
                    if src_mat and src_mat.get("file_path"):
                        src_info = media_service.probe(src_mat["file_path"])
                if name.startswith("视频超分"):
                    if "1080p" in name:
                        expect_w, label = 1920, "1080p"
                    else:
                        expect_w, label = int(src_info.get("width") or 0) * 2, "2x"
                    detail += f" → {info.get('width')}x{info.get('height')}（源 {src_info.get('width')}x{src_info.get('height')} × {label}）"
                    check("工具", f"{name} 分辨率已提升", int(info.get("width") or 0) == expect_w, detail)
                elif name.startswith("视频补帧"):
                    if "120fps" in name:
                        expect_fps = 120.0
                    else:
                        expect_fps = round(float(src_info.get("fps") or 0) * 2, 3)
                    detail += f" → {info.get('fps')}fps（源 {src_info.get('fps')}fps）"
                    check("工具", f"{name} 帧率已提升", abs(float(info.get("fps") or 0) - expect_fps) < 1, detail)
                else:
                    check("工具", f"{name} 产出文件", True, detail)
            elif status == "failed" and (res.get("error_code") in ENV_CODES):
                RESULTS.append(("工具", f"{name} 产出文件", "SKIP", f"code={res.get('error_code')} {str(res.get('error_message'))[:60]}"))
            else:
                check("工具", f"{name} 产出文件", False,
                      f"status={status} code={res.get('error_code')} err={str(res.get('error_message'))[:60]} paths={outputs}")

        # ---------------- 8. 备份 ----------------
        bk = call(client, "备份", "POST", f"{V1}/backups", body={"scope": "all", "format": "zip"})
        if bk:
            bt = wait_task(client, bk["task_id"])
            result = bt.get("result") or {}
            zip_path = result.get("target_path")
            print(f"  备份：{bt.get('status')} → {zip_path}")
            check("备份", "备份任务成功", bt.get("status") == "success", f"status={bt.get('status')}")
            check("备份", "备份产物真实存在", bool(zip_path) and Path(zip_path).exists(),
                  f"{Path(zip_path).stat().st_size if zip_path and Path(zip_path).exists() else 0} 字节")
            call(client, "备份", "GET", f"{V1}/backups", params={"page": 1, "page_size": 10})
            call(client, "备份", "GET", f"{V1}/backups/{bk['backup_id']}")
            call(client, "备份", "DELETE", f"{V1}/backups/{bk['backup_id']}", params={"delete_file": True})
        call(client, "备份", "GET", f"{V1}/backups/999999", expect_ok=False)
        SKIPPED.append("POST /backups/{id}/open-folder（会弹出资源管理器）")

        # ---------------- 9. 任务中心 ----------------
        call(client, "任务", "GET", f"{V1}/tasks", params={"page": 1, "page_size": 20})
        call(client, "任务", "GET", f"{V1}/tasks/summary")
        call(client, "任务", "POST", f"{V1}/tasks/clear-finished", body={"statuses": ["success"], "older_than_days": 0})
        call(client, "任务", "GET", f"{V1}/tasks/tsk_notexist", expect_ok=False)
        call(client, "任务", "POST", f"{V1}/tasks/tsk_notexist/pause", expect_ok=False)

        # ---------------- 10. 设置 ----------------
        st = call(client, "设置", "GET", f"{V1}/settings")
        check("设置", "设置项齐全（含 _meta）", bool(st) and "_meta" in (st or {}), f"keys={len(st or {})}")
        call(client, "设置", "PUT", f"{V1}/settings", body={"download.max_concurrent": 5, "system.theme": "dark"})
        call(client, "设置", "PUT", f"{V1}/settings", body={"nope.key": 1}, expect_ok=False)
        call(client, "设置", "PUT", f"{V1}/settings", body={"download.max_concurrent": 99}, expect_ok=False)
        call(client, "设置", "POST", f"{V1}/settings/reset", body={"keys": ["system.theme"]})
        call(client, "设置", "POST", f"{V1}/settings/storage/validate", body={"path": str(TMP / "newdir"), "create": True})
        sst = call(client, "设置", "GET", f"{V1}/settings/storage/stats")
        if sst:
            print(f"  存储：库 {sst['library_size']} 字节 / {sst['library_count']} 个，按分类 {len(sst['by_category'])} 组")
            check("设置", "存储统计按分类聚合", bool(sst["by_category"]), f"{len(sst['by_category'])} 组")
        cl = call(client, "设置", "POST", f"{V1}/settings/cleanup", body={
            "targets": ["temp", "cache", "orphan_db", "missing_files", "duplicates", "old_tasks"]})
        check("设置", "清理默认预演不删除", (cl or {}).get("dry_run") is True, f"dry_run={(cl or {}).get('dry_run')}")
        call(client, "设置", "POST", f"{V1}/settings/cleanup", body={"targets": ["temp", "cache"], "dry_run": False})
        call(client, "设置", "GET", f"{V1}/settings/naming-preview", params={"template": "{title}-{author}-{quality}", "date": "2026-10-03"})

        # ---------------- 11. 首页统计 ----------------
        dash = call(client, "统计", "GET", f"{V1}/stats/dashboard")
        if dash:
            print(f"  看板：{dash['materials']} 下载={dash['downloads']} 提示={[n['code'] for n in dash['notices']]}")
            need = {"materials", "downloads", "tasks", "storage", "by_platform", "by_media_type",
                    "recent_tasks", "recent_materials", "duplicates", "missing_count", "notices"}
            check("统计", "看板字段对齐 API.md 16.1", need <= set(dash), f"missing={sorted(need - set(dash))}")
            check("统计", "看板聚合到素材", dash["materials"]["total"] >= 1, f"total={dash['materials']['total']}")
        tr = call(client, "统计", "GET", f"{V1}/stats/trend", params={"days": 7, "metric": "download"})
        check("统计", "趋势返回 7 天", len((tr or {}).get("items", [])) == 7, f"items={len((tr or {}).get('items', []))}")
        call(client, "统计", "GET", f"{V1}/stats/activity", params={"limit": 10})

        # ---------------- 12. WebSocket ----------------
        try:
            with client.websocket_connect(f"{V1}/ws/tasks") as ws:
                first = ws.receive_json()
                print(f"  WS 首帧：{first.get('event')}")
                check("实时", "WS 首帧为 snapshot", first.get("event") == "snapshot", f"event={first.get('event')}")
                ws.send_json({"action": "ping", "ts": 123})
                pong = ws.receive_json()
                check("实时", "WS ping→pong", pong.get("event") == "pong", f"event={pong.get('event')}")
        except Exception as exc:  # noqa: BLE001
            check("实时", "WS 连接与心跳", False, str(exc)[:120])

    # ---------------- 汇总 ----------------
    counts: dict[str, int] = {}
    for _, _, verdict, _ in RESULTS:
        counts[verdict] = counts.get(verdict, 0) + 1
    print("\n=================== 自检汇总 ===================")
    for k in ("PASS", "PASS*", "SKIP", "INFO", "FAIL"):
        if counts.get(k):
            print(f"  {k:<7} {counts[k]}")
    failures = [(m, l, d) for m, l, v, d in RESULTS if v == "FAIL"]
    if failures:
        print("\n失败明细：")
        for m, l, d in failures:
            print(f"  [{m}] {l} → {d}")
    if SKIPPED:
        print("\n未自动执行的检查：")
        for s in SKIPPED:
            print(f"  - {s}")

    if args.report:
        lines = ["# 后端模块自检报告", "", f"- 时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"- 结果：PASS {counts.get('PASS', 0)} / FAIL {counts.get('FAIL', 0)}", "",
                 "| 模块 | 检查项 | 结果 | 详情 |", "|---|---|---|---|"]
        lines += [f"| {m} | {l} | {v} | {d.replace('|', '/')} |" for m, l, v, d in RESULTS]
        Path(args.report).write_text("\n".join(lines), encoding="utf-8")
        print(f"\n报告已写入：{args.report}")

    if not args.keep:
        shutil.rmtree(TMP, ignore_errors=True)
    else:
        print(f"\n临时目录保留：{TMP}")
    sys.stdout.flush()
    # 进程内任务线程池仍有在跑的任务时会阻塞解释器退出，这里直接结束进程
    os._exit(1 if failures else 0)


if __name__ == "__main__":
    main()
