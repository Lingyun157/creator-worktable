"""视频智能标注路由：FR-02。

含 CLIP 风格视觉特征 + 轻量线性分类头、多帧投票、关键词基线、从数据集训练。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.response import ok
from app.db.session import get_db
from app.schemas.classification import ClassifyFramesIn, ClassifyIn, TrainIn
from app.services.classification_service import ClassificationService

router = APIRouter()


def _service(db: Session) -> ClassificationService:
    return ClassificationService(db, model_dir=f"{config.data_dir}/classification")


@router.get("/classification/status", summary="分类头状态")
def status(db: Session = Depends(get_db), request: Request = None) -> dict:
    svc = _service(db)
    return ok({"trained": svc.has_head(), "model_path": str(svc.head_path)}, request=request)


@router.post("/classification/train", summary="从数据集训练分类头")
def train(payload: TrainIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).train_from_dataset(payload.dataset_id), request=request)


@router.post("/classification/classify", summary="标注单张图片或关键帧")
def classify(payload: ClassifyIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).classify_image(
            payload.file_path, top_k=payload.top_k, method=payload.method, hint=payload.hint
        ),
        request=request,
    )


@router.post("/classification/classify-frames", summary="多帧投票标注")
def classify_frames(
    payload: ClassifyFramesIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(
        _service(db).classify_video_frames(
            payload.frame_paths, top_k=payload.top_k, method=payload.method
        ),
        request=request,
    )
