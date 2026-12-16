"""QLoRA 训练路由：环境探测、配置预览、训练执行与评测记录。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.core.response import ok
from app.schemas.lora import LoraConfigIn, LoraEvalIn, LoraStartIn
from app.services.lora_service import LoraService

router = APIRouter()


def _service() -> LoraService:
    return LoraService()


@router.get("/lora/environment", summary="探测训练环境（依赖/GPU/显存）")
def environment(request: Request) -> dict:
    return ok(_service().environment(), request=request)


@router.post("/lora/{name}/preview", summary="预览训练配置与环境")
def preview(name: str, payload: LoraConfigIn, request: Request) -> dict:
    return ok(_service().preview(name, **payload.model_dump()), request=request)


@router.post("/lora/{name}/start", summary="启动 QLoRA 训练")
def start(name: str, payload: LoraStartIn, request: Request) -> dict:
    data = payload.model_dump()
    wait = data.pop("wait")
    timeout = data.pop("timeout")
    return ok(_service().start(name, wait=wait, timeout=timeout, **data), request=request)


@router.get("/lora/{name}/status", summary="查询训练产物状态")
def status(name: str, request: Request) -> dict:
    return ok(_service().status(name), request=request)


@router.post("/lora/{name}/evaluations", summary="记录一组评测对照")
def save_evaluation(name: str, payload: LoraEvalIn, request: Request) -> dict:
    return ok(_service().save_evaluation(name, **payload.model_dump()), request=request)


@router.get("/lora/evaluations", summary="列出全部评测对照")
def list_evaluations(request: Request) -> dict:
    return ok(_service().list_evaluations(), request=request)
