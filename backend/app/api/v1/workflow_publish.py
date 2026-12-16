"""工作流引擎与发布门禁路由：FR-09 / FR-10 / FR-11。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.core.response import ok
from app.db.session import get_db
from app.schemas.workflow_publish import (
    ApprovalCreateIn,
    ApprovalDecideIn,
    PublishConfirmIn,
    PublishPreviewIn,
    WorkflowCreateIn,
)
from app.services.publisher_service import PublishService
from app.services.workflow_service import WorkflowService

router = APIRouter()


# ----------------------------------------------------------------------
# 工作流
# ----------------------------------------------------------------------

@router.post("/workflows", summary="创建工作流实例")
def create_workflow(
    payload: WorkflowCreateIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(
        WorkflowService(db).create(payload.workflow_id, payload.steps, max_retries=payload.max_retries),
        request=request,
    )


@router.get("/workflows", summary="列出工作流实例")
def list_workflows(
    limit: int = Query(default=50, ge=1, le=200),
    request: Request = None,
    db: Session = Depends(get_db),
) -> dict:
    return ok(WorkflowService(db).list(limit), request=request)


@router.get("/workflows/{run_id}", summary="工作流详情")
def get_workflow(run_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(WorkflowService(db).serialize(WorkflowService(db).get(run_id)), request=request)


@router.post("/workflows/{run_id}/run", summary="执行/继续执行工作流")
def run_workflow(run_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(WorkflowService(db).run(run_id), request=request)


@router.post("/workflows/{run_id}/pause", summary="暂停工作流")
def pause_workflow(run_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(WorkflowService(db).pause(run_id), request=request)


@router.post("/workflows/{run_id}/resume", summary="从检查点恢复工作流")
def resume_workflow(run_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    return ok(WorkflowService(db).resume(run_id), request=request)


# ----------------------------------------------------------------------
# 发布门禁
# ----------------------------------------------------------------------

@router.post("/publish/preview", summary="发布预览（无副作用）")
def publish_preview(
    payload: PublishPreviewIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(PublishService(db).preview(payload.platform, payload.draft), request=request)


@router.post("/publish/approvals", summary="创建发布审批（暂停门禁）")
def create_approval(
    payload: ApprovalCreateIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(PublishService(db).create_approval(payload.draft, payload.version), request=request)


@router.post("/publish/approvals/{approval_id}/decide", summary="人工审批")
def decide_approval(
    approval_id: str,
    payload: ApprovalDecideIn,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    return ok(
        PublishService(db).decide(approval_id, payload.decision, version=payload.version),
        request=request,
    )


@router.post("/publish/confirm", summary="确认发布（校验 confirmToken）")
def publish_confirm(
    payload: PublishConfirmIn, request: Request, db: Session = Depends(get_db)
) -> dict:
    return ok(
        PublishService(db).publish(
            payload.platform, payload.draft, payload.confirm_token, version=payload.version
        ),
        request=request,
    )


@router.get("/publish/records", summary="发布记录")
def publish_records(
    limit: int = Query(default=50, ge=1, le=200),
    request: Request = None,
    db: Session = Depends(get_db),
) -> dict:
    return ok(PublishService(db).records(limit), request=request)
