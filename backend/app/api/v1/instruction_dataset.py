"""指令数据集路由：LoRA 微调数据源的构建、校验、划分与导出。"""

from __future__ import annotations

from fastapi import APIRouter, Query, Request

from app.core.response import ok
from app.schemas.instruction_dataset import (
    InstructionDatasetCreateIn,
    InstructionExamplesIn,
    InstructionImportIn,
)
from app.services.instruction_dataset_service import InstructionDatasetService

router = APIRouter()


def _service() -> InstructionDatasetService:
    return InstructionDatasetService()


@router.get("/instruction-datasets", summary="列出指令数据集")
def list_datasets(request: Request) -> dict:
    return ok(_service().list(), request=request)


@router.post("/instruction-datasets", summary="创建指令数据集")
def create_dataset(payload: InstructionDatasetCreateIn, request: Request) -> dict:
    return ok(
        _service().create(
            payload.name,
            domain=payload.domain,
            description=payload.description,
            split_seed=payload.split_seed,
            train_ratio=payload.train_ratio,
        ),
        request=request,
    )


@router.get("/instruction-datasets/{name}", summary="指令数据集详情")
def get_dataset(name: str, request: Request) -> dict:
    return ok(_service().detail(name), request=request)


@router.delete("/instruction-datasets/{name}", summary="删除指令数据集")
def delete_dataset(name: str, request: Request) -> dict:
    return ok({"deleted": _service().delete(name)}, request=request)


@router.post("/instruction-datasets/{name}/examples", summary="批量录入三元组")
def add_examples(name: str, payload: InstructionExamplesIn, request: Request) -> dict:
    return ok(_service().add_examples(name, [dict(e) for e in payload.examples]), request=request)


@router.delete("/instruction-datasets/{name}/examples/{index}", summary="删除一条样本")
def delete_example(name: str, index: int, request: Request) -> dict:
    return ok({"deleted": _service().delete_example(name, index)}, request=request)


@router.post("/instruction-datasets/{name}/import", summary="导入 Alpaca JSONL")
def import_jsonl(name: str, payload: InstructionImportIn, request: Request) -> dict:
    return ok(_service().import_jsonl(name, payload.content), request=request)


@router.post("/instruction-datasets/{name}/split", summary="固定种子 8:2 划分预览")
def split_dataset(name: str, request: Request, seed: int | None = Query(default=None)) -> dict:
    result = _service().split(name, seed=seed)
    return ok(
        {
            "seed": result["seed"],
            "train_count": result["train_count"],
            "eval_count": result["eval_count"],
        },
        request=request,
    )


@router.post("/instruction-datasets/{name}/export", summary="导出 Alpaca JSONL")
def export_dataset(name: str, request: Request, seed: int | None = Query(default=None)) -> dict:
    return ok(_service().export(name, seed=seed), request=request)
