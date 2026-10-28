"""AI 智能成片路由（第 15 章）。

Agent 不自己造视频：它把自然语言拆成剧本与分镜，交给图片模型配图，
最后由 Remotion 用代码逐帧渲染成 MP4。这条链路耗时较长（分钟级），
因此走任务中心异步执行，本模块只负责提交与产物读取。
"""

from __future__ import annotations

import json
import logging
import mimetypes
from pathlib import Path

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.v1.materials import _file_iterator
from app.core.errors import not_found, validation_error
from app.core.response import ok
from app.db.session import get_db
from app.schemas.agent import AgentGenerateIn
from app.services.agent.service import AgentService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["AI 成片"])


@router.get("/agent/capabilities", summary="AI 成片能力与环境探测（15.1）")
def capabilities(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(AgentService(db).capabilities(), request=request)


@router.post("/agent/generate", status_code=202, summary="提交自然语言创作任务（15.2）")
def generate(payload: AgentGenerateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(AgentService(db).submit(payload.model_dump()), request=request)


@router.get("/agent/runs/{task_id}", summary="查看创作中间产物（15.3）")
def get_run(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    service = AgentService(db)
    work_dir = service.run_dir(task_id)
    if not work_dir.exists():
        raise not_found("该创作任务尚无产物")

    def _read(name: str) -> dict | None:
        path = work_dir / name
        if not path.is_file():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    images_dir = work_dir / "images"
    images: list[dict] = []
    if images_dir.is_dir():
        for img in sorted(images_dir.glob("scene_*.png")):
            try:
                index = int(img.stem.split("_")[1])
            except (IndexError, ValueError):
                index = 0
            images.append(
                {
                    "index": index,
                    "name": img.name,
                    "url": f"/api/v1/agent/runs/{task_id}/images/{img.name}",
                }
            )

    video = work_dir / "output.mp4"
    props = _read("props.json") or {}
    return ok(
        {
            "task_id": task_id,
            "prompt": props.get("prompt") or "",
            "duration": props.get("duration") or 0,
            "aspect": props.get("aspect") or "16:9",
            "script": _read("script.json"),
            "storyboard": _read("storyboard.json"),
            "images": images,
            "video_path": str(video) if video.is_file() else None,
            "video_url": f"/api/v1/agent/runs/{task_id}/video" if video.is_file() else None,
        },
        request=request,
    )


@router.get("/agent/runs/{task_id}/video", summary="播放生成的成片")
def stream_video(task_id: str, request: Request, db: Session = Depends(get_db)) -> Response:
    path = AgentService(db).run_dir(task_id) / "output.mp4"
    if not path.is_file():
        raise not_found("成片尚未生成")
    content_type = mimetypes.guess_type(path.name)[0] or "video/mp4"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "no-cache"}
    return StreamingResponse(_file_iterator(path), media_type=content_type, headers=headers)


@router.get("/agent/runs/{task_id}/images/{name}", summary="读取分镜配图")
def get_image(task_id: str, name: str, db: Session = Depends(get_db)) -> Response:
    # 只允许读取 images 目录下的单层文件名，挡住路径穿越
    if "/" in name or "\\" in name or ".." in name:
        raise validation_error("非法的文件名")
    path = AgentService(db).run_dir(task_id) / "images" / name
    if not path.is_file():
        raise not_found("图片不存在")
    content_type = mimetypes.guess_type(path.name)[0] or "image/png"
    return Response(content=path.read_bytes(), media_type=content_type, headers={"Cache-Control": "max-age=3600"})
