"""帧工坊服务：视频 / 动图逐帧拆解、帧序列编辑与重新合成。

由 ``D:\\拆帧``（Frame Studio）移植进工作台：
  * 不再启动第二个 HTTP 服务 / 端口，复用本应用的 FastAPI 路由与 ffmpeg 配置；
  * 素材统一走 ``upload_service`` 的二进制直传暂存区，不再维护独立 uploads 目录；
  * 所有运行期数据写在 ``config.data_path / frame_studio``（项目位于 D 盘）；
  * 长任务（拆帧 / 导出）用后台线程 + 内存 job 表，支持进度轮询与取消。
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import threading
import time
import traceback
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from app.core.config import config
from app.core.errors import AppError, ErrorCode
from app.services import media as media_service
from app.services import upload_service

logger = logging.getLogger(__name__)

FORMAT_EXT = {"png": "png", "jpg": "jpg", "webp": "webp"}
_PID_RE = re.compile(r"^[0-9a-f]{12}$")
_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_LOCK = threading.RLock()
_JOBS: dict[str, dict[str, Any]] = {}
_MAX_JOBS = 100


# --------------------------------------------------------------------------
# 路径与依赖
# --------------------------------------------------------------------------

def workspace() -> Path:
    p = config.data_path / "frame_studio"
    p.mkdir(parents=True, exist_ok=True)
    return p


def projects_root() -> Path:
    p = workspace() / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def exports_root() -> Path:
    p = workspace() / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def project_dir(pid: str) -> Path:
    if not _PID_RE.fullmatch(pid or ""):
        raise RuntimeError("非法项目 ID")
    return projects_root() / pid


def ffmpeg_bin(override: str | None = None) -> str:
    exe = media_service.ffmpeg_path(override)
    if not exe:
        raise AppError(ErrorCode.TOOL_UNAVAILABLE, "未检测到 ffmpeg，请在「设置 → 工具」中配置路径")
    return exe


def ffprobe_bin(override: str | None = None) -> str | None:
    return media_service.ffprobe_path(override)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _as_float(value: Any, default: float = 0.0) -> float:
    try:
        f = float(value)
        return f if f == f and f not in (float("inf"), float("-inf")) else default
    except (TypeError, ValueError):
        return default


def _human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def safe_name(name: str) -> str:
    name = Path(str(name or "frames").replace("\\", "/")).name
    return (re.sub(r"[^\w\-+()（）\u4e00-\u9fff]", "_", name).strip() or "frames")[:40]


def probe_source(path: Path, ffmpeg_override: str | None = None) -> dict[str, Any]:
    """复用统一上传通道的探测实现，保证全局导入与帧工坊看到同一份元数据。"""
    return upload_service.detail_probe(path, ffmpeg_override)


# --------------------------------------------------------------------------
# 子进程执行（带进度与取消）
# --------------------------------------------------------------------------

def run_ffmpeg(
    cmd: list[str],
    job: dict[str, Any] | None = None,
    expected: int = 0,
    offset: float = 0.0,
    span: float = 100.0,
) -> None:
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", bufsize=1,
        creationflags=_CREATE_NO_WINDOW,
    )
    if job is not None:
        job["process"] = proc
    stderr_box: list[str] = []

    def drain_stderr() -> None:
        try:
            stderr_box.append(proc.stderr.read())
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=drain_stderr, daemon=True).start()
    try:
        for line in proc.stdout:
            line = line.strip()
            if job is not None and job.get("cancel"):
                proc.kill()
                break
            if job is not None and line.startswith("frame="):
                try:
                    done = int(line.split("=", 1)[1].strip())
                    ratio = min(1.0, done / max(1, expected)) if expected else 0.0
                    job["progress"] = round(offset + ratio * span, 1)
                    job["message"] = f"已输出 {done} 帧"
                except ValueError:
                    pass
        proc.wait()
        if job is not None and job.get("cancel"):
            raise RuntimeError("任务已取消")
        if proc.returncode != 0:
            err = (stderr_box[0] if stderr_box else "").strip() or "ffmpeg 执行失败"
            raise RuntimeError(err[-1500:])
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        if job is not None:
            job["process"] = None


def ffmpeg_quick(cmd: list[str]) -> str:
    proc = subprocess.run(
        cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        creationflags=_CREATE_NO_WINDOW, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or "ffmpeg 执行失败").strip()[-1200:])
    return proc.stdout


# --------------------------------------------------------------------------
# 后台任务表
# --------------------------------------------------------------------------

def new_job(kind: str) -> str:
    jid = uuid.uuid4().hex[:12]
    with _LOCK:
        if len(_JOBS) >= _MAX_JOBS:
            for old in sorted(_JOBS, key=lambda k: _JOBS[k]["created_ts"])[:20]:
                _JOBS.pop(old, None)
        _JOBS[jid] = {
            "id": jid, "kind": kind, "status": "running", "progress": 0.0,
            "message": "准备中", "result": None, "error": None, "cancel": False,
            "process": None, "created_at": _now(), "created_ts": time.time(),
        }
    return jid


def submit_job(kind: str, fn: Callable[[str], dict[str, Any]]) -> str:
    jid = new_job(kind)

    def runner() -> None:
        try:
            result = fn(jid)
            with _LOCK:
                _JOBS[jid].update(status="done", progress=100.0, message="完成", result=result)
        except Exception as exc:  # noqa: BLE001 - 后台线程必须兜住所有异常
            logger.error("帧工坊任务 %s 失败：%s", jid, exc)
            traceback.print_exc()
            with _LOCK:
                _JOBS[jid].update(
                    status="canceled" if _JOBS[jid].get("cancel") else "error",
                    error=str(exc), message=str(exc),
                )

    threading.Thread(target=runner, daemon=True, name=f"frame-{kind}-{jid}").start()
    return jid


def job_view(jid: str) -> dict[str, Any]:
    with _LOCK:
        job = _JOBS.get(jid)
        if not job:
            raise RuntimeError("任务不存在")
        return {k: v for k, v in job.items() if k not in ("process", "cancel", "created_ts")}


def cancel_job(jid: str) -> bool:
    with _LOCK:
        job = _JOBS.get(jid)
        if not job:
            return False
        job["cancel"] = True
        proc = job.get("process")
        if proc is not None and proc.poll() is None:
            proc.kill()
        return True


# --------------------------------------------------------------------------
# 项目清单
# --------------------------------------------------------------------------

def load_manifest(pid: str) -> tuple[Path, dict[str, Any]]:
    base = project_dir(pid)
    mf = base / "manifest.json"
    if not mf.exists():
        raise RuntimeError("项目不存在")
    with mf.open("r", encoding="utf-8") as f:
        return base, json.load(f)


def save_manifest(base: Path, mf: dict[str, Any]) -> None:
    mf["updated_at"] = _now()
    tmp = base / "manifest.tmp"
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(mf, f, ensure_ascii=False, indent=2)
    tmp.replace(base / "manifest.json")


def push_history(base: Path, mf: dict[str, Any]) -> None:
    hist = base / "history"
    hist.mkdir(exist_ok=True)
    items = sorted(hist.glob("*.json"))
    for old in items[:-29]:
        old.unlink(missing_ok=True)
    idx = int(items[-1].stem) + 1 if items else 1
    with (hist / f"{idx:06d}.json").open("w", encoding="utf-8") as f:
        json.dump({"frames": mf["frames"], "fps": mf.get("fps")}, f, ensure_ascii=False)


def pop_history(base: Path) -> dict[str, Any] | None:
    hist = base / "history"
    items = sorted(hist.glob("*.json"))
    if not items:
        return None
    target = items[-1]
    with target.open("r", encoding="utf-8") as f:
        snap = json.load(f)
    target.unlink(missing_ok=True)
    return snap


def list_projects() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for mf_path in projects_root().glob("*/manifest.json"):
        try:
            with mf_path.open("r", encoding="utf-8") as f:
                mf = json.load(f)
            out.append({
                "id": mf["id"], "name": mf["name"],
                "created_at": mf.get("created_at"), "updated_at": mf.get("updated_at"),
                "frames": len(mf["frames"]), "fps": mf.get("fps"),
                "width": mf.get("width"), "height": mf.get("height"),
                "format": mf.get("format"),
                "source": (mf.get("source") or {}).get("filename"),
            })
        except Exception:  # noqa: BLE001 - 单个损坏项目不影响列表
            continue
    return sorted(out, key=lambda x: x.get("updated_at") or "", reverse=True)


def project_view(mf: dict[str, Any]) -> dict[str, Any]:
    hist = project_dir(mf["id"]) / "history"
    return {
        "id": mf["id"], "name": mf["name"], "source": mf.get("source") or {},
        "options": mf.get("options") or {}, "format": mf["format"], "fps": mf["fps"],
        "width": mf["width"], "height": mf["height"],
        "frame_count_original": mf.get("frame_count_original", len(mf["frames"])),
        "frames": mf["frames"], "exports": mf.get("exports", []),
        "created_at": mf.get("created_at"), "updated_at": mf.get("updated_at"),
        "can_undo": bool(list(hist.glob("*.json"))) if hist.exists() else False,
    }


def referenced_uploads() -> set[str]:
    """仍被项目引用的 upload_id，清理暂存区时必须保留。"""
    used: set[str] = set()
    for mf_path in projects_root().glob("*/manifest.json"):
        try:
            with mf_path.open("r", encoding="utf-8") as f:
                uid = json.load(f).get("upload_id")
            if uid:
                used.add(uid)
        except Exception:  # noqa: BLE001
            continue
    return used


def delete_project(pid: str) -> bool:
    base = project_dir(pid)
    if not base.exists():
        return False
    shutil.rmtree(base, ignore_errors=True)
    shutil.rmtree(exports_root() / pid, ignore_errors=True)
    return True


def frame_abs(base: Path, filename: str) -> Path:
    return base / "frames" / filename


# --------------------------------------------------------------------------
# 拆帧
# --------------------------------------------------------------------------

def build_extract_cmd(ffmpeg: str, src: Path, opts: dict[str, Any], pattern: Path) -> list[str]:
    fmt = opts["format"]
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-progress", "pipe:1", "-nostats", "-i", str(src)]
    if opts["start"] > 0:
        cmd += ["-ss", f"{opts['start']:.6f}"]
    if opts.get("end") is not None:
        cmd += ["-t", f"{max(0.04, opts['end'] - opts['start']):.6f}"]
    filters: list[str] = []
    if opts["fps_mode"] == "custom":
        filters.append(f"fps={opts['fps']:.6f}")
    if opts.get("scale_width"):
        filters.append(f"scale={int(opts['scale_width'])}:-2")
    cmd += ["-map", "0:v:0", "-an", "-sn", "-dn", "-vf", ",".join(filters) if filters else "null"]
    if opts["fps_mode"] == "source":
        cmd += ["-fps_mode", "passthrough"]
    if opts.get("max_frames"):
        cmd += ["-frames:v", str(int(opts["max_frames"]))]
    if fmt == "png":
        cmd += ["-c:v", "png", "-compression_level", "3"]
    elif fmt == "jpg":
        cmd += ["-c:v", "mjpeg", "-q:v", "2"]
    else:
        cmd += ["-c:v", "libwebp", "-quality", "92", "-compression_level", "2"]
    cmd += ["-start_number", "1", str(pattern)]
    return cmd


def make_thumbs(ffmpeg: str, base: Path, fmt: str) -> bool:
    thumbs = base / "thumbs"
    thumbs.mkdir(exist_ok=True)
    try:
        ffmpeg_quick([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-start_number", "1", "-i", str(base / "frames" / f"f_%06d.{fmt}"),
            "-vf", "scale=-1:160,format=yuvj420p", "-fps_mode", "passthrough",
            "-c:v", "mjpeg", "-q:v", "5", "-start_number", "1",
            str(thumbs / "t_%06d.jpg"),
        ])
        return True
    except Exception as exc:  # noqa: BLE001 - 缩略图失败时回退原图预览
        logger.warning("帧工坊缩略图生成失败，回退原图：%s", exc)
        return False


def do_extract(jid: str, payload: dict[str, Any], ffmpeg_override: str | None = None) -> dict[str, Any]:
    ffmpeg = ffmpeg_bin(ffmpeg_override)
    src = upload_service.resolve(str(payload.get("upload_id") or ""))
    meta = probe_source(src, ffmpeg_override)
    if not meta.get("has_video"):
        raise RuntimeError("该素材没有视频流，无法拆帧")
    fmt = payload.get("format", "png")
    if fmt not in FORMAT_EXT:
        raise RuntimeError("不支持的输出格式")
    fps_mode = payload.get("fps_mode", "source")
    src_fps = meta["fps"]
    fps = _as_float(payload.get("fps"), src_fps) if fps_mode == "custom" else src_fps
    if fps <= 0 or fps > 240:
        raise RuntimeError("帧率需介于 0 与 240 之间")
    start = max(0.0, _as_float(payload.get("start"), 0.0))
    end = payload.get("end")
    end = _as_float(end, meta["duration"]) if end not in (None, "") else None
    if end is not None:
        end = min(max(end, start + 0.04), meta["duration"] or end)
    clip = (end if end is not None else meta["duration"]) - start
    if clip <= 0:
        raise RuntimeError("截取区间无效")

    opts = {
        "format": fmt, "fps_mode": fps_mode, "fps": round(fps, 6),
        "start": start, "end": end,
        "scale_width": int(payload.get("scale_width") or 0),
        "max_frames": int(payload.get("max_frames") or 0),
    }
    pid = uuid.uuid4().hex[:12]
    base = project_dir(pid)
    (base / "frames").mkdir(parents=True, exist_ok=True)
    pattern = base / "frames" / f"f_%06d.{fmt}"

    expected = max(1, round(clip * fps))
    if opts["max_frames"]:
        expected = min(expected, opts["max_frames"])
    if fps_mode == "source" and not opts["max_frames"] and start == 0 and end is None:
        expected = max(expected, meta["nb_frames"])

    with _LOCK:
        _JOBS[jid]["message"] = "正在拆解帧序列"
    run_ffmpeg(build_extract_cmd(ffmpeg, src, opts, pattern), _JOBS[jid], expected, 0, 88)

    files = sorted((base / "frames").glob(f"f_*.{fmt}"))
    if not files:
        raise RuntimeError("没有拆解出任何帧，请检查素材或截取区间")
    count = len(files)
    with _LOCK:
        _JOBS[jid].update(progress=92, message="正在生成预览缩略图")
    has_thumb = make_thumbs(ffmpeg, base, fmt)

    width = int(payload.get("scale_width") or meta["width"])
    height = meta["height"]
    if opts["scale_width"] and meta["width"]:
        height = int(round(meta["height"] * opts["scale_width"] / meta["width"]))
        height += height % 2

    frames = []
    for i, fp in enumerate(files, 1):
        frames.append({
            "id": uuid.uuid4().hex[:10],
            "file": fp.name,
            "thumb": f"t_{i:06d}.jpg" if has_thumb else fp.name,
            "has_thumb": has_thumb,
            "type": "original",
            "size": fp.stat().st_size,
        })
    mf: dict[str, Any] = {
        "id": pid,
        "name": payload.get("name") or Path(meta["filename"]).stem or "未命名项目",
        "created_at": _now(), "updated_at": _now(),
        "source": meta, "upload_id": src.name, "options": opts,
        "format": fmt, "fps": round(fps, 6), "fps_mode": fps_mode,
        "width": width, "height": height,
        "frame_count_original": count, "frames": frames,
        "exports": [],
    }
    save_manifest(base, mf)
    with (base / "original.json").open("w", encoding="utf-8") as f:
        json.dump({"frames": frames, "fps": mf["fps"]}, f, ensure_ascii=False)
    return {"project_id": pid, "frames": count, "project": project_view(mf)}


# --------------------------------------------------------------------------
# 帧编辑
# --------------------------------------------------------------------------

def normalize_upload(ffmpeg: str, src: Path, target: Path, mf: dict[str, Any]) -> None:
    """把用户上传的替换 / 补帧图片统一到项目尺寸与格式，保证可重新合成。"""
    w, h = int(mf["width"]), int(mf["height"])
    if w <= 0 or h <= 0:
        raise RuntimeError("项目尺寸信息缺失")
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1")
    fmt = mf["format"]
    cmd = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-vf", vf, "-frames:v", "1", "-map", "0:v:0"]
    if fmt == "png":
        cmd += ["-c:v", "png", "-compression_level", "3"]
    elif fmt == "jpg":
        cmd += ["-c:v", "mjpeg", "-q:v", "2"]
    else:
        cmd += ["-c:v", "libwebp", "-quality", "92"]
    cmd += [str(target)]
    ffmpeg_quick(cmd)

    thumb_target = target.parent.parent / "thumbs" / (target.stem + ".jpg")
    if thumb_target.parent.exists():
        ffmpeg_quick([
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(target),
            "-vf", "scale=-1:160,format=yuvj420p", "-frames:v", "1",
            "-c:v", "mjpeg", "-q:v", "5", str(thumb_target),
        ])


def find_index(mf: dict[str, Any], frame_id: str) -> int:
    for i, fr in enumerate(mf["frames"]):
        if fr["id"] == frame_id:
            return i
    raise RuntimeError("目标帧不存在，请刷新后重试")


def edit_frames(
    pid: str, action: str, payload: dict[str, Any], ffmpeg_override: str | None = None
) -> dict[str, Any]:
    with _LOCK:
        base, mf = load_manifest(pid)
        frames: list[dict[str, Any]] = mf["frames"]
        ids = payload.get("ids") or []
        if not isinstance(ids, list):
            raise RuntimeError("参数错误")
        if action not in {"replace", "insert", "delete", "double", "undo", "restore"}:
            raise RuntimeError("未知操作")
        if action != "undo":
            push_history(base, mf)
        # 只有真正需要把上传图片归一化到项目尺寸时才要求 ffmpeg；
        # 「后方插入补帧」只是复制相邻帧，ffmpeg 缺失时也应可用。
        needs_normalize = action == "replace" or (action == "insert" and payload.get("upload_id"))
        ffmpeg = ffmpeg_bin(ffmpeg_override) if needs_normalize else None

        if action == "replace":
            if len(ids) != 1:
                raise RuntimeError("替换帧请只选中一帧")
            idx = find_index(mf, ids[0])
            src = upload_service.resolve(str(payload.get("upload_id") or ""))
            fname = f"custom_{uuid.uuid4().hex[:10]}.{mf['format']}"
            normalize_upload(ffmpeg, src, frame_abs(base, fname), mf)
            frames[idx] = {
                "id": uuid.uuid4().hex[:10], "file": fname,
                "thumb": Path(fname).stem + ".jpg", "has_thumb": True,
                "type": "replaced", "size": frame_abs(base, fname).stat().st_size,
            }

        elif action == "insert":
            if not ids:
                raise RuntimeError("请先选中帧")
            positions = sorted((find_index(mf, i) for i in ids), reverse=True)
            upload_id = payload.get("upload_id")
            for pos in positions:
                if upload_id:
                    src = upload_service.resolve(str(upload_id))
                    fname = f"custom_{uuid.uuid4().hex[:10]}.{mf['format']}"
                    normalize_upload(ffmpeg, src, frame_abs(base, fname), mf)
                    item = {
                        "id": uuid.uuid4().hex[:10], "file": fname,
                        "thumb": Path(fname).stem + ".jpg", "has_thumb": True,
                        "type": "inserted", "size": frame_abs(base, fname).stat().st_size,
                    }
                else:
                    ref = frames[pos]
                    fname = f"custom_{uuid.uuid4().hex[:10]}.{mf['format']}"
                    shutil.copy2(frame_abs(base, ref["file"]), frame_abs(base, fname))
                    has_thumb = bool(ref.get("has_thumb", True))
                    thumb_src = base / "thumbs" / ref["thumb"]
                    if has_thumb and thumb_src.exists():
                        shutil.copy2(thumb_src, base / "thumbs" / (Path(fname).stem + ".jpg"))
                    else:
                        has_thumb = False
                    item = {
                        "id": uuid.uuid4().hex[:10], "file": fname,
                        "thumb": Path(fname).stem + ".jpg" if has_thumb else fname,
                        "has_thumb": has_thumb,
                        "type": "inserted", "size": frame_abs(base, fname).stat().st_size,
                    }
                frames.insert(pos + 1, item)

        elif action == "delete":
            idxs = sorted({find_index(mf, i) for i in ids}, reverse=True)
            for i in idxs:
                frames.pop(i)
            if not frames:
                raise RuntimeError("至少保留一帧")

        elif action == "double":
            for i in range(len(frames) - 1, -1, -1):
                ref = frames[i]
                fname = f"custom_{uuid.uuid4().hex[:10]}.{mf['format']}"
                shutil.copy2(frame_abs(base, ref["file"]), frame_abs(base, fname))
                thumb_src = base / "thumbs" / ref["thumb"]
                has_thumb = bool(ref.get("has_thumb", True)) and thumb_src.exists()
                if has_thumb:
                    shutil.copy2(thumb_src, base / "thumbs" / (Path(fname).stem + ".jpg"))
                frames.insert(i + 1, {
                    "id": uuid.uuid4().hex[:10], "file": fname,
                    "thumb": Path(fname).stem + ".jpg" if has_thumb else fname,
                    "has_thumb": has_thumb,
                    "type": "inserted", "size": frame_abs(base, fname).stat().st_size,
                })
            mf["fps"] = round(mf["fps"] * 2, 6)
            mf["options"]["fps"] = mf["fps"]

        elif action == "undo":
            snap = pop_history(base)
            if snap is None:
                raise RuntimeError("没有可撤销的操作")
            mf["frames"] = snap["frames"]
            mf["fps"] = snap.get("fps", mf["fps"])
            mf["options"]["fps"] = mf["fps"]

        elif action == "restore":
            with (base / "original.json").open("r", encoding="utf-8") as f:
                snap = json.load(f)
            mf["frames"] = snap["frames"]
            mf["fps"] = snap.get("fps", mf["fps"])
            mf["options"]["fps"] = mf["fps"]

        else:
            raise RuntimeError("未知操作")

        save_manifest(base, mf)
        return project_view(mf)


def purge_unused(pid: str) -> dict[str, Any]:
    """删除未被当前序列引用的帧文件 / 缩略图 / 历史快照，释放磁盘。"""
    with _LOCK:
        base, mf = load_manifest(pid)
        used_f = {fr["file"] for fr in mf["frames"]}
        original = base / "original.json"
        if original.exists():
            with original.open("r", encoding="utf-8") as f:
                used_f |= {fr["file"] for fr in json.load(f)["frames"]}
        used_t = {fr["thumb"] for fr in mf["frames"]}
        removed, freed = 0, 0
        for folder, used in ((base / "frames", used_f), (base / "thumbs", used_t)):
            for fp in folder.glob("*"):
                if fp.is_file() and fp.name not in used:
                    freed += fp.stat().st_size
                    fp.unlink()
                    removed += 1
        hist = base / "history"
        for fp in hist.glob("*.json"):
            fp.unlink()
        return {"removed": removed, "freed": _human_size(freed)}


# --------------------------------------------------------------------------
# 导出
# --------------------------------------------------------------------------

def build_export_cmd(
    ffmpeg: str, kind: str, pattern: str, fps: float, out: Path
) -> list[str]:
    if kind == "mp4":
        return [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-progress", "pipe:1", "-nostats",
            "-framerate", f"{fps:.6f}", "-start_number", "1", "-i", pattern,
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2,setsar=1",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out),
        ]
    if kind == "gif":
        return [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-progress", "pipe:1", "-nostats",
            "-framerate", f"{fps:.6f}", "-start_number", "1", "-i", pattern,
            "-vf", "split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=3",
            "-loop", "0", str(out),
        ]
    raise RuntimeError("不支持的导出类型")


def do_export(
    jid: str, pid: str, payload: dict[str, Any], ffmpeg_override: str | None = None
) -> dict[str, Any]:
    with _LOCK:
        base, mf = load_manifest(pid)
        frames = list(mf["frames"])
        fmt = mf["format"]
        fps = _as_float(payload.get("fps"), mf["fps"])
        kind = payload.get("type", "mp4")
        if kind not in ("mp4", "gif", "zip"):
            raise RuntimeError("不支持的导出类型")
        if fps <= 0 or fps > 240:
            raise RuntimeError("帧率不合法")
        seq = exports_root() / pid / f"seq_{uuid.uuid4().hex[:8]}"
        seq.mkdir(parents=True, exist_ok=True)
        out_dir = exports_root() / pid
        stamp = datetime.now().strftime("%H%M%S")
        stem = safe_name(mf["name"])

    try:
        with _LOCK:
            _JOBS[jid]["message"] = "正在整理帧序列"
        for i, fr in enumerate(frames, 1):
            shutil.copy2(frame_abs(base, fr["file"]), seq / f"f_{i:06d}.{fmt}")
            if i % 25 == 0:
                _JOBS[jid]["progress"] = round(5 + 10 * i / max(1, len(frames)), 1)
        pattern = str(seq / f"f_%06d.{fmt}")

        ffmpeg = ffmpeg_bin(ffmpeg_override) if kind != "zip" else ""
        if kind == "zip":
            out = out_dir / f"{stem}_帧序列_{stamp}.zip"
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for i, fr in enumerate(frames, 1):
                    zf.write(seq / f"f_{i:06d}.{fmt}", f"frames/frame_{i:06d}.{fmt}")
                info = {
                    "project": mf["name"], "frames": len(frames), "fps": fps,
                    "width": mf["width"], "height": mf["height"],
                    "format": fmt, "exported_at": _now(),
                }
                zf.writestr("manifest.json", json.dumps(info, ensure_ascii=False, indent=2))
                zf.writestr(
                    "README.txt",
                    "创作者工作台 · 帧工坊 帧序列\r\n"
                    f"帧数: {len(frames)}\r\n帧率: {fps}\r\n"
                    f"尺寸: {mf['width']}x{mf['height']}\r\n"
                    "按 frame_000001 顺序命名，替换后可重新合成。\r\n",
                )
            _JOBS[jid]["progress"] = 100
        else:
            label = "合成" if kind == "mp4" else "动图"
            out = out_dir / f"{stem}_{label}_{stamp}.{kind}"
            with _LOCK:
                _JOBS[jid]["message"] = "正在编码 MP4" if kind == "mp4" else "正在生成 GIF"
            run_ffmpeg(build_export_cmd(ffmpeg, kind, pattern, fps, out), _JOBS[jid], len(frames), 15, 85)

        rel = str(out.relative_to(workspace())).replace("\\", "/")
        with _LOCK:
            base, mf = load_manifest(pid)
            exports = mf.get("exports", [])
            exports.insert(0, {
                "name": out.name, "path": rel, "type": kind,
                "size": out.stat().st_size, "created_at": _now(),
                "fps": fps, "frames": len(frames),
            })
            mf["exports"] = exports[:20]
            save_manifest(base, mf)
        return {
            "file": out.name, "path": rel, "size": out.stat().st_size,
            "type": kind, "fps": fps, "frames": len(frames),
        }
    finally:
        shutil.rmtree(seq, ignore_errors=True)


def resolve_workspace_path(rel: str) -> Path:
    """把导出记录的相对路径解析回工作区文件，拒绝路径穿越。"""
    base = workspace().resolve()
    target = (base / rel).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise RuntimeError("文件不存在或路径非法")
    return target


def resolve_frame_file(pid: str, folder: str, filename: str) -> Path:
    if folder not in ("frames", "thumbs") or "/" in filename or "\\" in filename or ".." in filename:
        raise RuntimeError("非法帧路径")
    base = project_dir(pid).resolve()
    target = (base / folder / filename).resolve()
    if not target.is_relative_to(base) or target.parent != base / folder or not target.is_file():
        raise RuntimeError("帧文件不存在")
    return target
