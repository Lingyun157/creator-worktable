"""素材库路由（docs/API.md 第九、十章）。

注意路由声明顺序：所有静态子路径（duplicates / authors / stats / verify /
import / scan-dir / batch / dedup）必须先于 `/materials/{material_id}`，
否则会被路径参数吞掉。
"""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.constants import MediaType, Platform, TaskType
from app.core.errors import AppError, ErrorCode, file_missing, invalid_path
from app.core.response import build_page, ok
from app.core.utils import copy_to_clipboard, fmt_dt, open_in_explorer, validate_target_dir
from app.db.session import get_db
from app.schemas.common import DeleteResultIn
from app.schemas.material import (
    DedupCleanIn,
    DuplicateMergeIn,
    DuplicateScanIn,
    ExportToEditorIn,
    MaterialBatchIn,
    MaterialImportIn,
    MaterialScanIn,
    MaterialUpdateIn,
    MaterialUploadImportIn,
    MaterialVerifyIn,
)
from app.services import media as media_service, upload_service
from app.services.dedup_service import DedupService
from app.services.material_service import MaterialService
from app.services.settings_service import SettingsService
from app.services.task_service import TaskService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["素材库"])

# 1x1 灰色 PNG，缩略图生成失败时的占位图
_PLACEHOLDER_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d4944415478da63f8cfc0f01f0005000001ff9d5a9e0000000049454e44ae426082"
)



# ==========================================================================
# 静态子路径（务必在 /{material_id} 之前）
# ==========================================================================


@router.post("/materials/duplicates/scan", status_code=202, summary="触发重复检测（10.1）")
def scan_duplicates(payload: DuplicateScanIn, request: Request, db: Session = Depends(get_db)) -> dict:
    task = TaskService(db).create_and_enqueue(
        type_=TaskType.DEDUP_SCAN,
        title="重复素材检测",
        params=payload.model_dump(),
        max_retries=0,
    )
    return ok({"task_id": task.id, "status": task.status}, request=request)


@router.get("/materials/duplicates", summary="重复素材分组（10.2）")
def list_duplicates(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    strategy: str = "keep_highest_quality",
    db: Session = Depends(get_db),
) -> dict:
    return ok(DedupService(db).list_groups(page=page, page_size=page_size, strategy=strategy), request=request)


@router.post("/materials/duplicates/merge", summary="合并重复素材（10.3）")
def merge_duplicates(payload: DuplicateMergeIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DedupService(db).merge(payload.model_dump()), request=request)


@router.post("/materials/dedup/clean", summary="一键清理重复素材（10.4）")
def clean_duplicates(payload: DedupCleanIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(DedupService(db).clean(payload.model_dump()), request=request)


@router.get("/materials/authors", summary="作者列表（9.11）")
def list_authors(
    request: Request,
    keyword: str | None = None,
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db),
) -> dict:
    return ok({"items": MaterialService(db).authors(keyword=keyword, limit=limit)}, request=request)


@router.get("/materials/stats", summary="素材库统计（9.12）")
def material_stats(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(MaterialService(db).stats(), request=request)


@router.post("/materials/verify", summary="校验素材文件存在性（9.13）")
def verify_materials(payload: MaterialVerifyIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(MaterialService(db).verify(payload.ids or None), request=request)


@router.post("/materials/scan-dir", summary="导入前预扫描（9.7）")
def scan_directory(payload: MaterialScanIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(MaterialService(db).scan_directory(payload.path, recursive=payload.recursive), request=request)


@router.post("/materials/import", status_code=202, summary="导入本地素材（9.6）")
def import_materials(payload: MaterialImportIn, request: Request, db: Session = Depends(get_db)) -> dict:
    materials = MaterialService(db)

    # 立即校验路径，避免把错误留到后台任务里
    materials.collect_import_files(payload.paths, recursive=payload.recursive, limit=1)

    params = payload.model_dump()
    if params.get("category_id") is None:
        # 本地导入默认归档「自用素材」（API.md 4.7）
        category = materials.default_category_for(Platform.LOCAL, None)
        params["category_id"] = category

    task = TaskService(db).create_and_enqueue(
        type_=TaskType.IMPORT,
        title=f"导入本地素材（{len(payload.paths)} 个路径）",
        params=params,
        max_retries=0,
    )
    return ok(
        {"task_ids": [task.id], "scanned": 0, "message": "已提交后台导入任务，进度请订阅 ws/tasks"},
        request=request,
    )


@router.post("/materials/import-uploads", status_code=202, summary="导入拖放上传的暂存文件（9.6b）")
def import_uploaded(payload: MaterialUploadImportIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """把统一上传通道里的暂存文件登记进素材库。

    浏览器拖入的文件拿不到本机绝对路径，因此这里不使用 scan-dir，
    而是直接以暂存文件路径为源；导入任务结束后会回收对应暂存文件。
    """
    materials = MaterialService(db)
    paths = [str(upload_service.resolve(uid)) for uid in payload.upload_ids]
    category = payload.category_id or materials.default_category_for(Platform.LOCAL, None)
    params = {
        "paths": paths,
        "recursive": False,
        "mode": payload.mode,
        "category_id": category,
        "tags": payload.tags,
        "skip_duplicate": payload.skip_duplicate,
        "upload_ids": payload.upload_ids,
    }

    if payload.wait:
        # 「拖入即选中」场景：同步入库，直接拿到 material_ids，无需订阅任务
        target_dir = materials.resolve_target_dir(category_id=category, platform=Platform.LOCAL)
        created: list[int] = []
        skipped = 0
        for raw in paths:
            try:
                material = materials.import_one(
                    Path(raw), mode="copy", category_id=category, tags=payload.tags,
                    skip_duplicate=payload.skip_duplicate, target_dir=target_dir,
                )
            except AppError as exc:
                logger.warning("暂存文件导入失败：%s（%s）", raw, exc.message)
                skipped += 1
                continue
            if material is None:
                skipped += 1
            else:
                db.flush()
                created.append(material.id)
        db.commit()
        for uid in payload.upload_ids:
            upload_service.delete(uid)
        return ok({
            "task_ids": [], "material_ids": created,
            "imported": len(created), "skipped": skipped,
            "message": f"已导入 {len(created)} 个素材",
        }, request=request)

    task = TaskService(db).create_and_enqueue(
        type_=TaskType.IMPORT,
        title=f"导入拖放素材（{len(paths)} 个文件）",
        params=params,
        max_retries=0,
    )
    return ok(
        {"task_ids": [task.id], "scanned": 0, "message": "已提交后台导入任务，进度请订阅 ws/tasks"},
        request=request,
    )


@router.post("/materials/batch", summary="批量操作素材（9.5）")
def batch_materials(payload: MaterialBatchIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(MaterialService(db).batch(payload.model_dump()), request=request)


# ==========================================================================
# 列表与单条
# ==========================================================================


@router.get("/materials", summary="素材列表与检索（9.1）")
def list_materials(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    keyword: str | None = None,
    category_id: int | None = None,
    include_subcategory: bool = True,
    tag_ids: list[int] | None = Query(None),
    tag_names: list[str] | None = Query(None),
    media_type: list[str] | None = Query(None),
    platform: list[str] | None = Query(None),
    author: str | None = None,
    quality: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    min_duration: float | None = None,
    max_duration: float | None = None,
    status: str | None = None,
    only_duplicate: bool = False,
    sort_by: str = "created_at",
    order: str = "desc",
    db: Session = Depends(get_db),
) -> dict:
    service = MaterialService(db)
    rows, total, facets = service.list_materials(
        page=page,
        page_size=page_size,
        keyword=keyword,
        category_id=category_id,
        include_subcategory=include_subcategory,
        tag_ids=tag_ids,
        tag_names=tag_names,
        media_types=media_type,
        platforms=platform,
        author=author,
        quality=quality,
        start_date=start_date,
        end_date=end_date,
        min_duration=min_duration,
        max_duration=max_duration,
        status=status,
        only_duplicate=only_duplicate,
        sort_by=sort_by,
        order=order,
    )
    items = service.serialize_many(rows)
    return ok(build_page(items, total, page, page_size, facets=facets), request=request)


@router.get("/materials/{material_id}", summary="素材详情（9.2）")
def get_material(material_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    service = MaterialService(db)
    return ok(service.serialize(service.get(material_id)), request=request)


@router.patch("/materials/{material_id}", summary="更新素材（9.3）")
def update_material(
    material_id: int,
    payload: MaterialUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    service = MaterialService(db)
    provided = payload.provided_fields()
    material = service.update(material_id, payload.model_dump(), provided)
    return ok(service.serialize(material), request=request)


@router.delete("/materials/{material_id}", summary="删除素材（9.4）")
def delete_material(
    material_id: int,
    request: Request,
    delete_file: bool = Query(False),
    db: Session = Depends(get_db),
) -> dict:
    return ok(MaterialService(db).delete(material_id, delete_file=delete_file), request=request)


# ==========================================================================
# 预览与快捷复用
# ==========================================================================


@router.get("/materials/{material_id}/stream", summary="在线预览（支持 Range，9.8）")
def stream_material(
    material_id: int,
    request: Request,
    download: bool = Query(False),
    db: Session = Depends(get_db),
) -> Response:
    service = MaterialService(db)
    material = service.get(material_id)
    path = Path(material.file_path)
    if not path.exists() or not path.is_file():
        raise file_missing(str(path))

    size = path.stat().st_size
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    headers = {
        "Accept-Ranges": "bytes",
        "Cache-Control": "no-cache",
    }
    if download:
        from urllib.parse import quote

        headers["Content-Disposition"] = f"attachment; filename*=UTF-8''{quote(path.name)}"

    range_header = request.headers.get("range")
    if not range_header:
        # 不声明固定 Content-Length：素材文件可能在下载中持续增长，
        # 若 stat 时刻的 size 小于实际流出字节，会触发 uvicorn 的
        # "Response content longer than Content-Length" 崩溃。
        # 改用分块传输（chunked），客户端仍可经 Range 请求精确分段。
        headers.pop("Content-Length", None)
        return StreamingResponse(_file_iterator(path), media_type=content_type, headers=headers)

    try:
        unit, _, rng = range_header.partition("=")
        start_str, _, end_str = rng.partition("-")
        if start_str:
            # 普通范围：bytes=start-end / bytes=start-
            start = int(start_str)
            end = int(end_str) if end_str else size - 1
        elif end_str:
            # RFC 7233 后缀范围：bytes=-N 表示「最后 N 字节」
            # （旧实现把它当成「从头到 N」，返回的是文件头，拖尾校验/流媒体会拿到错数据）
            suffix = int(end_str)
            if suffix <= 0:
                raise ValueError
            start = max(0, size - suffix)
            end = size - 1
        else:
            raise ValueError
        if unit.strip().lower() != "bytes" or start < 0 or end >= size or start > end:
            raise ValueError
    except ValueError:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{size}"},
            content=b"",
        )

    length = end - start + 1
    headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    headers["Content-Length"] = str(length)
    return StreamingResponse(
        _file_iterator(path, start, length),
        status_code=206,
        media_type=content_type,
        headers=headers,
    )


def _file_iterator(path: Path, start: int = 0, length: int | None = None, chunk: int = 1024 * 256):
    remaining = length
    with path.open("rb") as fh:
        fh.seek(start)
        while True:
            read_size = chunk if remaining is None else min(chunk, remaining)
            if read_size <= 0:
                break
            data = fh.read(read_size)
            if not data:
                break
            if remaining is not None:
                remaining -= len(data)
            yield data


@router.get("/materials/{material_id}/thumbnail", summary="素材缩略图（9.9）")
def material_thumbnail(
    material_id: int,
    db: Session = Depends(get_db),
    w: int = Query(320, ge=32, le=1920),
    h: int = Query(180, ge=32, le=1920),
) -> Response:
    service = MaterialService(db)
    material = service.get(material_id)
    settings = SettingsService(db)

    if material.media_type == MediaType.IMAGE:
        path = Path(material.file_path)
        if path.exists():
            content_type = mimetypes.guess_type(path.name)[0] or "image/jpeg"
            return StreamingResponse(_file_iterator(path), media_type=content_type)

    cache_file = media_service.thumbnail_cache_file(material, w, h)
    if not cache_file.exists():
        source, source_type = media_service.thumbnail_source(material)
        ok_flag = media_service.make_thumbnail(
            source, cache_file, w, h, settings.ffmpeg_path(), source_type
        )
        if not ok_flag and material.cover_url:
            _fetch_cover(material.cover_url, cache_file)
        if not cache_file.exists():
            return Response(content=_PLACEHOLDER_PNG, media_type="image/png")

    return StreamingResponse(_file_iterator(cache_file), media_type="image/jpeg")


def _fetch_cover(url: str, target: Path) -> bool:
    try:
        import httpx

        with httpx.stream("GET", url, timeout=15, follow_redirects=True) as resp:
            resp.raise_for_status()
            with target.open("wb") as fh:
                for chunk in resp.iter_bytes(64 * 1024):
                    fh.write(chunk)
        return True
    except Exception:  # noqa: BLE001 - 封面拉取失败不影响主流程
        return False


@router.get("/materials/{material_id}/path", summary="获取素材路径（9.10）")
def material_path(material_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    material = MaterialService(db).get(material_id)
    path = Path(material.file_path)
    return ok(
        {
            "id": material.id,
            "file_path": material.file_path,
            "exists": path.exists(),
            "size": material.file_size,
        },
        request=request,
    )


@router.post("/materials/{material_id}/open-folder", summary="打开所在文件夹（9.10）")
def material_open_folder(material_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    material = MaterialService(db).get(material_id)
    if not Path(material.file_path).exists():
        raise file_missing(material.file_path)
    return ok({"opened": open_in_explorer(material.file_path, select=True), "path": material.file_path}, request=request)


@router.post("/materials/{material_id}/copy-path", summary="复制路径到剪贴板（9.10）")
def material_copy_path(material_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    material = MaterialService(db).get(material_id)
    return ok({"copied": copy_to_clipboard(material.file_path), "path": material.file_path}, request=request)


@router.post("/materials/{material_id}/export-to-editor", summary="导入剪辑软件（9.10）")
def material_export_to_editor(
    material_id: int,
    payload: ExportToEditorIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    material = MaterialService(db).get(material_id)
    result = _export_to_editor(material, payload.target, payload.draft_name)
    return ok(result, request=request)


def _export_to_editor(material, target: str, draft_name: str | None) -> dict:
    """导入剪映 / Premiere。

    剪映：在草稿目录创建 draft 文件夹并登记到 root_meta_info.json。
    Premiere：无法可靠生成 .prproj，降级为在素材箱目录生成清单文件（fallback=True）。
    """
    import json
    import shutil
    import uuid
    from datetime import datetime

    source = Path(material.file_path)
    if not source.exists():
        raise file_missing(material.file_path)

    if target == "jianying":
        candidates = [
            Path.home() / "AppData/Local/JianyingPro/User Data/Projects/com.lveditor.draft",
            Path.home() / "Movies/JianyingPro/User Data/Projects/com.lveditor.draft",
        ]
        draft_root = next((c for c in candidates if c.exists()), None)
        if draft_root is None:
            raise AppError(ErrorCode.INVALID_PATH, "未找到剪映草稿目录，请确认已安装剪映并创建过草稿")

        name = draft_name or f"工作台素材_{material.id}"
        draft_dir = draft_root / name
        draft_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, draft_dir / source.name)

        draft_content = {
            "draft_id": str(uuid.uuid4()).upper(),
            "draft_name": name,
            "draft_fold_path": str(draft_dir),
            "create_time": int(datetime.now().timestamp()),
            "materials": {
                "videos": [
                    {
                        "id": str(uuid.uuid4()).upper(),
                        "path": str(draft_dir / source.name),
                        "type": "video",
                        "duration": int((material.duration or 0) * 1_000_000),
                        "width": material.width or 1920,
                        "height": material.height or 1080,
                    }
                ]
            },
            "tracks": [],
        }
        draft_file = draft_dir / "draft_content.json"
        draft_file.write_text(json.dumps(draft_content, ensure_ascii=False, indent=2), encoding="utf-8")

        meta_file = draft_root / "root_meta_info.json"
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8")) if meta_file.exists() else {"all_draft_store": []}
            store = meta.setdefault("all_draft_store", [])
            store = [d for d in store if d.get("draft_name") != name]
            store.append(
                {
                    "draft_name": name,
                    "draft_fold_path": str(draft_dir),
                    "draft_id": draft_content["draft_id"],
                    "tm_draft_create": draft_content["create_time"],
                }
            )
            meta["all_draft_store"] = store
            meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        except (OSError, json.JSONDecodeError) as exc:  # noqa: BLE001
            logger.warning("登记剪映草稿元数据失败：%s", exc)

        return {
            "target": "jianying",
            "draft_path": str(draft_file),
            "imported": True,
            "fallback": False,
            "message": f"已导入剪映草稿「{name}」",
        }

    # Premiere：生成素材清单，供用户在 PR 中批量导入
    target_dir = validate_target_dir(str(Path(material.file_path).parent / "premiere_import"), create=True)
    manifest = target_dir / "premiere_manifest.txt"
    line = f"{material.file_path}\n"
    with manifest.open("a", encoding="utf-8") as fh:
        fh.write(line)
    return {
        "target": "premiere",
        "draft_path": str(manifest),
        "imported": True,
        "fallback": True,
        "message": "Premiere 无法直接生成工程文件，已生成素材清单文件，可在 PR 中批量导入该目录素材",
    }
