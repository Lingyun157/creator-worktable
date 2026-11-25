"""创作工具路由（docs/API.md 第十三章）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.tool import (
    AnimeDenoiseIn,
    CompressIn,
    ConvertIn,
    CropCoverIn,
    DurationIn,
    ExtractAudioIn,
    InterpolateIn,
    SubtitleIn,
    TrimIn,
    UpscaleIn,
)
from app.services.anime_denoise_service import AnimeDenoiseService
from app.services.enhance_service import EnhanceService
from app.services.tool_service import ToolService

router = APIRouter(tags=["创作工具"])


@router.get("/tools", summary="工具清单与可用性（13.1）")
def list_tools(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).list_tools(), request=request)


@router.post("/tools/convert", status_code=202, summary="格式转换（13.2）")
def convert(payload: ConvertIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_convert(payload.model_dump()), request=request)


@router.post("/tools/trim", status_code=202, summary="片段截取（13.3）")
def trim(payload: TrimIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_trim(payload.model_dump()), request=request)


@router.post("/tools/extract-audio", status_code=202, summary="音视频分离（13.4）")
def extract_audio(payload: ExtractAudioIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_extract_audio(payload.model_dump()), request=request)


@router.post("/tools/compress", status_code=202, summary="画质压缩（13.5）")
def compress(payload: CompressIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_compress(payload.model_dump()), request=request)


@router.post("/tools/duration", summary="批量时长统计（13.6，同步）")
def duration(payload: DurationIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).duration(payload.model_dump()), request=request)


@router.post("/tools/subtitle", status_code=202, summary="字幕提取（13.7）")
def subtitle(payload: SubtitleIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_subtitle(payload.model_dump()), request=request)


@router.post("/tools/crop-cover", status_code=202, summary="封面裁剪（13.8）")
def crop_cover(payload: CropCoverIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).submit_crop_cover(payload.model_dump()), request=request)


@router.post("/tools/upscale", status_code=202, summary="视频超分辨率（13.10）")
def upscale(payload: UpscaleIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """提升视频分辨率：2~4 倍放大或指定 1080P/4K；AI 程序缺失时自动降级 ffmpeg。"""
    return ok(EnhanceService(db).submit_upscale(payload.model_dump()), request=request)


@router.post("/tools/interpolate", status_code=202, summary="视频补帧（13.11）")
def interpolate(payload: InterpolateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """运动补偿插帧提升帧率（如 30fps → 60fps）。"""
    return ok(EnhanceService(db).submit_interpolate(payload.model_dump()), request=request)


@router.post("/tools/anime-denoise", status_code=202, summary="GPT 二次元图去噪（13.12）")
def anime_denoise(payload: AnimeDenoiseIn, request: Request, db: Session = Depends(get_db)) -> dict:
    """调用本机 gpt-anime-denoise 去除 GPT 生图的鱼鳞纹，产出登记为图片素材。"""
    return ok(AnimeDenoiseService(db).submit(payload.model_dump()), request=request)


@router.get("/tools/tasks/{task_id}/output", summary="工具产出信息（13.9）")
def tool_output(task_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(ToolService(db).task_output(task_id), request=request)
