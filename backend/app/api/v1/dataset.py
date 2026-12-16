"""数据集路由：数据集构建、标注、固定种子划分与 JSONL 导出（FR-03 / FR-13）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.dataset import (
    DatasetCreateIn,
    DatasetUpdateIn,
    SampleCreateIn,
    SampleUpdateIn,
    SamplesFromMaterialsIn,
)
from app.services.dataset_service import DatasetService

router = APIRouter()


def _service(db: Session) -> DatasetService:
    return DatasetService(db)


@router.get("/datasets", summary="列出数据集")
def list_datasets(
    domain: str | None = Query(default=None),
    request: Request = None,
    db: Session = Depends(get_db),
) -> dict:
    return ok(_service(db).list(domain=domain), request=request)


@router.post("/datasets", summary="创建数据集")
def create_dataset(payload: DatasetCreateIn, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(
        _service(db).create(
            payload.name,
            description=payload.description,
            domain=payload.domain,
            version=payload.version,
            split_seed=payload.split_seed,
            train_ratio=payload.train_ratio,
        ),
        request=request,
    )


@router.get("/datasets/stats", summary="数据集统计")
def dataset_stats(request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).stats(), request=request)


@router.get("/datasets/{dataset_id}", summary="数据集详情（含样本）")
def get_dataset(dataset_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).detail(dataset_id), request=request)


@router.patch("/datasets/{dataset_id}", summary="更新数据集")
def update_dataset(
    dataset_id: int, payload: DatasetUpdateIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(
        _service(db).update(
            dataset_id,
            name=payload.name,
            description=payload.description,
            domain=payload.domain,
            version=payload.version,
            split_seed=payload.split_seed,
            train_ratio=payload.train_ratio,
        ),
        request=request,
    )


@router.delete("/datasets/{dataset_id}", summary="删除数据集")
def delete_dataset(dataset_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok({"deleted": _service(db).delete(dataset_id)}, request=request)


@router.post("/datasets/{dataset_id}/samples", summary="录入样本")
def add_sample(
    dataset_id: int, payload: SampleCreateIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(
        _service(db).add_sample(
            dataset_id,
            file_path=payload.file_path,
            media_type=payload.media_type,
            domain=payload.domain,
            labels=payload.labels,
            confidence=payload.confidence,
            label_source=payload.label_source,
            source_url=payload.source_url,
            source_type=payload.source_type,
            material_id=payload.material_id,
            note=payload.note,
        ),
        request=request,
    )


@router.post("/datasets/{dataset_id}/samples/from-materials", summary="从素材库批量导入样本")
def add_samples_from_materials(
    dataset_id: int,
    payload: SamplesFromMaterialsIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    return ok(_service(db).add_from_materials(dataset_id, payload.material_ids), request=request)


@router.patch("/datasets/{dataset_id}/samples/{sample_id}", summary="人工修正样本标签")
def update_sample(
    dataset_id: int,
    sample_id: int,
    payload: SampleUpdateIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        _service(db).update_sample(
            dataset_id,
            sample_id,
            labels=payload.labels,
            domain=payload.domain,
            note=payload.note,
            confidence=payload.confidence,
        ),
        request=request,
    )


@router.delete("/datasets/{dataset_id}/samples/{sample_id}", summary="删除样本")
def delete_sample(
    dataset_id: int, sample_id: int, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok({"deleted": _service(db).delete_sample(dataset_id, sample_id)}, request=request)


@router.post("/datasets/{dataset_id}/split", summary="固定种子 8:2 划分训练/测试集")
def split_dataset(dataset_id: int, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(_service(db).split(dataset_id), request=request)


@router.post("/datasets/{dataset_id}/export", summary="导出 JSONL 数据集")
def export_dataset(
    dataset_id: int,
    output_dir: str | None = Query(default=None, description="导出目录，缺省用配置的数据目录"),
    request: Request = None,
    db: Session = Depends(get_db),
) -> dict:
    return ok(_service(db).export(dataset_id, output_dir), request=request)
