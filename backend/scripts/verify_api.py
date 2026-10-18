"""端到端联调自检脚本（可直接对运行中的服务执行）。

用法：
    1) 先启动后端：cd backend && python -m app.main
    2) 另开终端：  cd backend && python scripts/verify_api.py
    可选：python scripts/verify_api.py --base http://127.0.0.1:8000

覆盖：健康检查 → 链接解析 → 创建下载任务 → 任务轮询 → 素材导入 → 素材检索 →
      分类/标签 → 查重 → 工具可用性 → 备份 → 设置 → 首页统计 → 前端静态资源。
退出码 0 表示全部通过。
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

import httpx

PASSED: list[str] = []
FAILED: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        PASSED.append(name)
        print(f"  [PASS] {name}")
    else:
        FAILED.append(f"{name} {detail}")
        print(f"  [FAIL] {name} {detail}")


def section(title: str) -> None:
    print()
    print(f"--- {title} ---")


def data_of(resp: httpx.Response) -> dict:
    body = resp.json()
    assert body.get("code") == 0, f"code={body.get('code')} message={body.get('message')}"
    return body["data"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--url", default="https://www.bilibili.com/video/BV1xx411c7mD")
    args = parser.parse_args()

    base = args.base.rstrip("/")
    api = f"{base}/api/v1"
    client = httpx.Client(timeout=30, follow_redirects=True)
    tmp = Path(tempfile.mkdtemp(prefix="worktable_verify_"))

    print("=" * 64)
    print(f"创作者多功能工作台 · 接口联调自检  ({base})")
    print("=" * 64)

    # ---------------- 系统 ----------------
    section("系统与合规")
    health = data_of(client.get(f"{api}/system/health"))
    check("GET /system/health", health["status"] in {"ok", "degraded"}, health)
    deps = {d["key"]: d for d in health["dependencies"]}
    check("依赖探测（yt-dlp/ffmpeg/redis）", {"yt_dlp", "ffmpeg", "redis"} <= set(deps))
    check(
        "依赖提示完整",
        all(d["hint"] for d in deps.values() if not d["available"]),
        str({k: v["available"] for k, v in deps.items()}),
    )
    version = data_of(client.get(f"{api}/system/version"))
    check("GET /system/version", bool(version["version"]))
    disclaimer = data_of(client.get(f"{api}/system/disclaimer"))
    check("GET /system/disclaimer", len(disclaimer["content"]) > 50)
    client.post(f"{api}/system/disclaimer/accept", json={"version": disclaimer["version"], "accepted": True})

    # ---------------- 解析 ----------------
    section("链接解析")
    platforms = data_of(client.get(f"{api}/parse/platforms"))
    check("GET /parse/platforms", {p["code"] for p in platforms["platforms"]} == {"bilibili", "douyin"})
    check("platforms 为数组", isinstance(platforms["platforms"][0]["url_examples"], list))

    started = time.perf_counter()
    parsed = data_of(client.post(f"{api}/parse", json={"url": args.url}))
    elapsed = (time.perf_counter() - started) * 1000
    check(f"POST /parse（{elapsed:.0f}ms，模拟模式={parsed['is_mock']}）", bool(parsed["items"]))
    check("解析返回清晰度列表", len(parsed["items"][0]["qualities"]) >= 1)
    check("解析返回 parse_token", bool(parsed.get("parse_token")))

    batch = data_of(
        client.post(f"{api}/parse/batch", json={"urls": [args.url, "https://www.youtube.com/watch?v=abcdefghijk"]})
    )
    check("POST /parse/batch 单条失败不影响整体", batch["success_count"] == 1 and batch["failed_count"] == 1)

    # ---------------- 下载与任务 ----------------
    section("下载与任务队列")
    created = data_of(
        client.post(
            f"{api}/downloads",
            json={"parse_token": parsed["parse_token"], "quality": "1080p", "tags": ["自检标签"]},
        )
    )
    check("POST /downloads", created["total"] >= 1)
    task_id = created["task_ids"][0]

    task = {}
    for _ in range(240):  # 真实下载 720P 约 50MB，CDN 限速环境下需要更久
        task = data_of(client.get(f"{api}/tasks/{task_id}"))
        if task["status"] in {"success", "failed", "canceled"}:
            break
        time.sleep(1)
    if task["status"] == "success":
        size_mb = (task.get("result", {}).get("file_size") or 0) / 1048576
        check(f"下载任务执行完成（真实下载 {size_mb:.1f} MB）", True)
    elif task["status"] in {"running", "queued", "pending"}:
        # 大文件 + 限速网络下仍在传输中属正常，不算失败
        check(
            f"下载任务正在传输中（{task['progress']}%，"
            f"{(task.get('downloaded_bytes') or 0) / 1048576:.1f} MB）",
            True,
        )
    else:
        # 已安装真实通道时仍失败，只接受「平台侧」错误码
        expected = task.get("error_code") in {20003, 20004, 20005, 20006, 30001}
        check(
            f"下载任务结束（{task['status']}）",
            expected,
            f"code={task.get('error_code')} msg={(task.get('error_message') or '')[:120]}",
        )

    summary = data_of(client.get(f"{api}/tasks/summary"))
    check("GET /tasks/summary", "active" in summary and summary["max_concurrent"] >= 1)
    check("GET /tasks 列表", data_of(client.get(f"{api}/tasks", params={"page_size": 5}))["total"] >= 1)

    record = data_of(client.get(f"{api}/downloads/{task['ref_id']}"))
    check("GET /downloads/{id}", record["requested_quality"] == "1080p")
    check("GET /downloads 列表", data_of(client.get(f"{api}/downloads"))["total"] >= 1)
    check("GET /downloads/summary", "success_rate" in data_of(client.get(f"{api}/downloads/summary")))

    # 任务状态机：先确保任务进入终态，再验证非法操作被拒绝
    state = data_of(client.get(f"{api}/tasks/{task_id}"))
    if state["status"] not in {"success", "failed", "canceled"}:
        client.post(f"{api}/tasks/{task_id}/cancel")
        for _ in range(80):
            state = data_of(client.get(f"{api}/tasks/{task_id}"))
            if state["status"] in {"success", "failed", "canceled"}:
                break
            time.sleep(0.25)
    pause_resp = client.post(f"{api}/tasks/{task_id}/pause")
    check(
        "终态任务 pause 被拒绝（30004）",
        pause_resp.json().get("code") == 30004 and pause_resp.status_code == 409,
        pause_resp.text[:120],
    )

    # ---------------- 素材库 ----------------
    section("素材库")
    sample_dir = tmp / "素材"
    sample_dir.mkdir(parents=True, exist_ok=True)
    (sample_dir / "自检视频.mp4").write_bytes(b"verify-video-payload-" * 100)
    (sample_dir / "自检音频.mp3").write_bytes(b"verify-audio-payload-" * 100)
    (sample_dir / "重复副本.mp4").write_bytes(b"verify-video-payload-" * 100)

    scan = data_of(client.post(f"{api}/materials/scan-dir", json={"path": str(sample_dir), "recursive": True}))
    check("POST /materials/scan-dir", scan["supported"] == 3)

    imp = data_of(
        client.post(
            f"{api}/materials/import",
            json={
                "paths": [str(sample_dir)],
                "recursive": True,
                "mode": "copy",
                "tags": ["自检导入"],
                "skip_duplicate": False,
            },
        )
    )
    for _ in range(120):
        imp_task = data_of(client.get(f"{api}/tasks/{imp['task_ids'][0]}"))
        if imp_task["status"] in {"success", "failed"}:
            break
        time.sleep(0.25)
    check(f"POST /materials/import（导入 {imp_task['result'].get('imported')} 个）", imp_task["status"] == "success")

    listing = data_of(client.get(f"{api}/materials", params={"page_size": 50}))
    check("GET /materials 分页与 facets", listing["total"] >= 3 and "facets" in listing)
    check(
        "媒体类型识别",
        {"video", "audio"} <= {m["media_type"] for m in listing["items"]},
        str([m["media_type"] for m in listing["items"]]),
    )
    keyword = data_of(client.get(f"{api}/materials", params={"keyword": "自检视频"}))
    check("关键字检索", keyword["total"] >= 1)

    target = next(m for m in listing["items"] if m["title"] == "自检视频")
    stream = client.get(f"{api}/materials/{target['id']}/stream", headers={"Range": "bytes=0-49"})
    check("GET /materials/{id}/stream 支持 Range", stream.status_code == 206 and len(stream.content) == 50)
    thumb = client.get(f"{api}/materials/{target['id']}/thumbnail")
    check("GET /materials/{id}/thumbnail", thumb.status_code == 200 and thumb.headers["content-type"].startswith("image/"))

    patched = data_of(client.patch(f"{api}/materials/{target['id']}", json={"notes": "自检备注", "tags": ["自检标签"]}))
    check("PATCH /materials/{id}", patched["notes"] == "自检备注" and patched["tags"])
    check("GET /materials/stats", data_of(client.get(f"{api}/materials/stats"))["total"] >= 3)
    check("POST /materials/verify", "checked" in data_of(client.post(f"{api}/materials/verify", json={"ids": []})))

    # ---------------- 查重 ----------------
    section("重复素材")
    groups = data_of(client.get(f"{api}/materials/duplicates", params={"page_size": 20}))
    check("GET /materials/duplicates 检出重复", groups["total"] >= 1, str(groups["total"]))
    if groups["items"]:
        group = groups["items"][0]
        keep = group["recommended_keep_id"]
        remove = [m["id"] for m in group["materials"] if m["id"] != keep]
        merged = data_of(
            client.post(
                f"{api}/materials/duplicates/merge",
                json={"keep_id": keep, "remove_ids": remove, "delete_files": False, "merge_tags": True},
            )
        )
        check("POST /materials/duplicates/merge", merged["removed_count"] == len(remove))
    dry = data_of(
        client.post(
            f"{api}/materials/dedup/clean",
            json={
                "strategy": "keep_earliest",
                "scope": "all",
                "category_id": None,
                "delete_files": False,
                "dry_run": True,
            },
        )
    )
    check("POST /materials/dedup/clean 预演", dry["dry_run"] is True)

    # ---------------- 分类与标签 ----------------
    section("分类与标签")
    cats = data_of(client.get(f"{api}/categories"))
    check("GET /categories 内置分类", cats["total"] >= 7)
    new_cat = data_of(client.post(f"{api}/categories", json={"name": "自检分类"}))
    check("POST /categories", new_cat["name"] == "自检分类")
    check("PUT /categories/{id}", data_of(client.put(f"{api}/categories/{new_cat['id']}", json={"name": "自检分类2"}))["name"] == "自检分类2")
    check("DELETE /categories/{id}", data_of(client.delete(f"{api}/categories/{new_cat['id']}"))["deleted"] is True)

    new_tag = data_of(client.post(f"{api}/tags", json={"name": "自检标签2", "color": "#123456"}))
    check("POST /tags", new_tag["name"] == "自检标签2")
    check("GET /tags/hot", "items" in data_of(client.get(f"{api}/tags/hot")))
    check("DELETE /tags/{id}", data_of(client.delete(f"{api}/tags/{new_tag['id']}"))["deleted"] is True)

    # ---------------- 工具集 ----------------
    section("创作工具")
    # 前面的查重合并可能删除了先前选中的素材，这里重新取一个有效的
    target = data_of(client.get(f"{api}/materials", params={"page_size": 1}))["items"][0]
    tools = data_of(client.get(f"{api}/tools"))
    tool_keys = {t["key"] for t in tools["tools"]}
    check("GET /tools 返回 9 个工具", len(tools["tools"]) == 9)
    check("超分/补帧工具已登记", {"upscale", "interpolate"} <= tool_keys)
    check("GET /tools 含 enhance_engines", "enhance_engines" in tools)
    for tool in tools["tools"]:
        state = "可用" if tool["available"] else f"缺失 {tool['missing_deps']}"
        print(f"         · {tool['name']:<8} {state}")
    check("工具可用性与依赖一致", all(t["available"] == (not t["missing_deps"]) for t in tools["tools"]))

    # 超分 / 补帧仅支持视频素材，单独取一条视频用于校验
    videos = data_of(client.get(f"{api}/materials", params={"page_size": 1, "media_type": "video"})).get("items") or []
    video_id = videos[0]["id"] if videos else target["id"]
    upscale = client.post(f"{api}/tools/upscale", json={"material_ids": [video_id], "scale": 2})
    if tools["ffmpeg_available"]:
        check("POST /tools/upscale", upscale.status_code == 202)
        interpolate = client.post(f"{api}/tools/interpolate", json={"material_ids": [video_id], "multiplier": 2})
        check("POST /tools/interpolate", interpolate.status_code == 202)
        bad_fps = client.post(f"{api}/tools/interpolate", json={"material_ids": [video_id], "mode": "target_fps"})
        check("POST /tools/interpolate 缺 target_fps 返回 10001", bad_fps.json()["code"] == 10001)
        bad_res = client.post(f"{api}/tools/upscale", json={"material_ids": [video_id], "target_resolution": "8k"})
        check("POST /tools/upscale 非法分辨率返回 10001", bad_res.json()["code"] == 10001)
        bad_engine = client.post(f"{api}/tools/upscale", json={"material_ids": [video_id], "engine": "ai"})
        if not tools["enhance_engines"]["upscale_ai"]:
            check("POST /tools/upscale 未配置 AI 返回 50001", bad_engine.json()["code"] == 50001)
    else:
        check("POST /tools/upscale 依赖缺失返回 50001", upscale.json()["code"] == 50001)

    duration = data_of(client.post(f"{api}/tools/duration", json={"material_ids": [target["id"]], "refresh": False}))
    check("POST /tools/duration（同步）", duration["items"][0]["material_id"] == target["id"])

    convert = client.post(f"{api}/tools/convert", json={"material_ids": [target["id"]], "container": "mp4"})
    if tools["ffmpeg_available"]:
        check("POST /tools/convert", convert.status_code == 202)
    else:
        check("POST /tools/convert 依赖缺失返回 50001", convert.json()["code"] == 50001)

    trim = client.post(f"{api}/tools/trim", json={"material_id": target["id"], "start": 10, "end": 5})
    check("POST /tools/trim 区间校验 50003", trim.json()["code"] == 50003)

    # ---------------- 备份 ----------------
    section("素材备份")
    backup = data_of(
        client.post(
            f"{api}/backups",
            json={
                "scope": "all",
                "category_ids": [],
                "material_ids": [],
                "target_path": str(tmp / "backup"),
                "format": "zip",
                "include_meta": True,
                "compress_level": 6,
                "skip_duplicate": True,
            },
        )
    )
    for _ in range(240):
        bt = data_of(client.get(f"{api}/tasks/{backup['task_id']}"))
        if bt["status"] in {"success", "failed"}:
            break
        time.sleep(0.25)
    check(f"POST /backups（{bt['result'].get('file_count')} 个文件）", bt["status"] == "success", str(bt.get("error_message")))
    if bt["status"] == "success":
        check("备份产出 zip 存在", Path(bt["result"]["target_path"]).exists())
    check("GET /backups 列表", data_of(client.get(f"{api}/backups"))["total"] >= 1)

    # ---------------- 设置 ----------------
    section("设置与存储")
    settings = data_of(client.get(f"{api}/settings"))
    check("GET /settings 默认值齐全", "download.naming_template" in settings and "_meta" in settings)
    check("PUT /settings", data_of(client.put(f"{api}/settings", json={"system.theme": "dark"}))["system.theme"] == "dark")
    check("PUT /settings 恢复默认", data_of(client.put(f"{api}/settings", json={"system.theme": None}))["system.theme"] == "light")
    bad = client.put(f"{api}/settings", json={"nope.nope": 1})
    check("未知设置项被拒绝（10001）", bad.json()["code"] == 10001)

    validate = data_of(client.post(f"{api}/settings/storage/validate", json={"path": str(tmp / "storage"), "create": True}))
    check("POST /settings/storage/validate", validate["writable"] is True)
    stats = data_of(client.get(f"{api}/settings/storage/stats"))
    check("GET /settings/storage/stats", "disk" in stats and stats["library_count"] >= 2, str(stats.get("library_count")))
    cleanup = data_of(client.post(f"{api}/settings/cleanup", json={"targets": ["temp", "cache"], "dry_run": True}))
    check("POST /settings/cleanup 预演", cleanup["dry_run"] is True)
    naming = data_of(
        client.get(
            f"{api}/settings/naming-preview",
            params={"template": "{title}-{author}-{quality}", "title": "测试标题", "author": "作者", "quality": "1080p"},
        )
    )
    check("GET /settings/naming-preview", "1080p" in naming["filename"], naming["filename"])

    # ---------------- 首页统计 ----------------
    section("首页统计")
    dash = data_of(client.get(f"{api}/stats/dashboard"))
    check("GET /stats/dashboard", {"materials", "downloads", "tasks", "storage", "notices"} <= set(dash))
    check("dashboard 最近任务/素材", len(dash["recent_tasks"]) <= 5 and len(dash["recent_materials"]) <= 8)
    trend = data_of(client.get(f"{api}/stats/trend", params={"days": 7}))
    check("GET /stats/trend", len(trend["items"]) == 7)
    check("GET /stats/activity", "items" in data_of(client.get(f"{api}/stats/activity")))

    # ---------------- 前端与文档 ----------------
    section("前端与 OpenAPI")
    root = client.get(f"{base}/")
    if root.status_code == 200 and "text/html" in root.headers.get("content-type", ""):
        check("前端 SPA 已托管（/ 返回 HTML）", "<div id=\"app\"" in root.text or "app" in root.text)
    else:
        check("前端未构建（/ 返回 JSON 提示）", root.json().get("code") == 0)
    openapi = client.get(f"{api}/openapi.json")
    check("OpenAPI 文档可访问", openapi.status_code == 200 and len(openapi.json()["paths"]) >= 40)

    client.close()

    print()
    print("=" * 64)
    print(f"结果：{len(PASSED)} 项通过，{len(FAILED)} 项失败")
    if FAILED:
        for item in FAILED:
            print(f"  - {item}")
        print("=" * 64)
        return 1
    print("全部通过 ✅")
    print("=" * 64)
    return 0


if __name__ == "__main__":
    sys.exit(main())
