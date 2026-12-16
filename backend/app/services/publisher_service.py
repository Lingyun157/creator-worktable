"""统一发布层：Publisher 接口 + 抖音 CLI / Mock 适配器 + 审批门禁（FR-10 / FR-11）。

发布是不可逆写操作，因此实行严格门禁：
1. preview(draft) 只生成预览，不产生任何外部副作用；
2. publish(draft, confirm_token) 必须提供已 approved 的审批 ID，且草稿版本与审批一致；
3. 未通过门禁时返回 PAUSED 状态，绝不调用真实发布命令。

Mock 适配器执行相同的状态转换但只写本地日志，保证无授权环境下可稳定演示（PRD 3.4 可降级原则）。
"""

from __future__ import annotations

import json
import logging
import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import validation_error
from app.db.models import Approval, PublishRecord

logger = logging.getLogger(__name__)


class Publisher(ABC):
    """统一发布接口。"""

    name: str = "base"

    @abstractmethod
    def preview(self, draft: dict[str, Any]) -> dict[str, Any]:
        """生成发布预览，不产生副作用。"""

    @abstractmethod
    def do_publish(self, draft: dict[str, Any]) -> dict[str, Any]:
        """真正执行发布（仅在门禁通过后由服务层调用）。"""


class MockPublisher(Publisher):
    name = "mock"

    def preview(self, draft: dict[str, Any]) -> dict[str, Any]:
        return {
            "platform": "mock",
            "title": draft.get("title", ""),
            "file": draft.get("file"),
            "steps": ["mock:upload", "mock:cover", "mock:submit"],
            "side_effects": False,
        }

    def do_publish(self, draft: dict[str, Any]) -> dict[str, Any]:
        steps = [
            {"step": "upload", "status": "ok", "media_id": f"mock_media_{uuid.uuid4().hex[:8]}"},
            {"step": "cover", "status": "ok", "skipped": not draft.get("cover_image")},
            {"step": "submit", "status": "ok", "external_id": f"mock_post_{uuid.uuid4().hex[:10]}"},
        ]
        return {"success": True, "external_id": steps[-1]["external_id"], "steps": steps}


class DouyinPublisher(Publisher):
    name = "douyin"

    def __init__(self, db: Session) -> None:
        self.db = db

    def preview(self, draft: dict[str, Any]) -> dict[str, Any]:
        from app.services.douyin_cli_service import DouyinCliService

        svc = DouyinCliService(self.db)
        return svc.video_publish(
            file=draft.get("file"),
            video_id=draft.get("video_id"),
            title=draft.get("title", ""),
            cover_image=draft.get("cover_image"),
            cover_tsp=draft.get("cover_tsp"),
            private_status=int(draft.get("private_status", 0)),
            download_type=draft.get("download_type"),
            confirm=False,  # --dry-run，无副作用
        )

    def do_publish(self, draft: dict[str, Any]) -> dict[str, Any]:
        """真实投稿：复用已接入的 CLI，confirm=True 才写远端。"""
        from app.services.douyin_cli_service import DouyinCliService

        svc = DouyinCliService(self.db)
        return svc.video_publish(
            file=draft.get("file"),
            video_id=draft.get("video_id"),
            title=draft.get("title", ""),
            cover_image=draft.get("cover_image"),
            cover_tsp=draft.get("cover_tsp"),
            private_status=int(draft.get("private_status", 0)),
            download_type=draft.get("download_type"),
            confirm=True,
        )


class PublishService:
    def __init__(self, db: Session) -> None:
        self.db = db

    @staticmethod
    def _loads_dict(value: str | None) -> dict[str, Any]:
        try:
            data = json.loads(value or "{}")
            return data if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    def _publisher(self, platform: str) -> Publisher:
        if platform == "mock":
            return MockPublisher()
        if platform == "douyin":
            return DouyinPublisher(self.db)
        raise validation_error(f"不支持的发布平台：{platform}")

    def preview(self, platform: str, draft: dict[str, Any]) -> dict[str, Any]:
        pub = self._publisher(platform)
        result = pub.preview(draft)
        return {
            "platform": platform,
            "adapter": pub.name,
            "preview": result,
            "notice": "这是预览方案，不会产生外部副作用。发布前需要人工审批确认。",
        }

    def create_approval(self, draft: dict[str, Any], version: str = "v1") -> dict[str, Any]:
        """创建审批请求：工作流执行到发布节点时进入暂停。"""
        aid = f"ap_{uuid.uuid4().hex[:12]}"
        session_id = f"ws_{uuid.uuid4().hex[:12]}"
        ap = Approval(id=aid, session_id=session_id, version=version,
                      draft=json.dumps(draft, ensure_ascii=False), decision="pending")
        self.db.add(ap)
        self.db.commit()
        return {
            "approval_id": aid,
            "session_id": session_id,
            "version": version,
            "status": "PAUSED",
            "draft": draft,
            "notice": "发布已暂停，等待人工审批。未经确认不会发布。",
        }

    def decide(self, approval_id: str, decision: str, *, version: str | None = None) -> dict[str, Any]:
        if decision not in {"approved", "rejected"}:
            raise validation_error("审批决定只能是 approved 或 rejected")
        ap = self.db.get(Approval, approval_id)
        if ap is None:
            raise validation_error("审批记录不存在")
        if ap.decision != "pending":
            raise validation_error("该审批已处理，不能重复决定")
        if version is not None and version != ap.version:
            raise validation_error("草稿版本已变化，原审批失效，请重新审批")
        ap.decision = decision
        ap.decided_at = datetime.now()
        self.db.commit()
        return {
            "approval_id": approval_id,
            "decision": decision,
            "confirm_token": ap.id if decision == "approved" else None,
        }

    def publish(
        self,
        platform: str,
        draft: dict[str, Any],
        confirm_token: str,
        *,
        version: str | None = None,
    ) -> dict[str, Any]:
        """发布门禁：校验 confirmToken 与版本，通过才执行，否则返回 PAUSED。"""
        ap = self.db.get(Approval, confirm_token)
        if ap is None or ap.decision != "approved":
            return {
                "status": "PAUSED",
                "reason": "confirm_token 无效或审批未通过",
                "external_id": None,
            }
        # 版本变化即审批失效：既比 version 字段，也比草稿内容指纹（防止只改内容不改版本号绕过门禁）
        draft_fingerprint = json.dumps(draft, ensure_ascii=False, sort_keys=True)
        approved_fingerprint = json.dumps(
            self._loads_dict(ap.draft), ensure_ascii=False, sort_keys=True
        )
        if (version is not None and version != ap.version) or draft_fingerprint != approved_fingerprint:
            return {"status": "PAUSED", "reason": "草稿版本或内容已变化，原审批失效", "external_id": None}

        pub = self._publisher(platform)
        rid = f"pub_{uuid.uuid4().hex[:12]}"
        record = PublishRecord(
            id=rid, platform=platform, adapter=pub.name, status="started", approval_id=confirm_token,
            log=json.dumps([{"step": "gate", "status": "passed", "approval": confirm_token}], ensure_ascii=False),
        )
        self.db.add(record)
        self.db.commit()
        try:
            result = pub.do_publish(draft)
            logs = json.loads(record.log)
            logs.extend(result.get("steps", []))
            record.log = json.dumps(logs, ensure_ascii=False)
            record.status = "success" if result.get("success", True) else "failed"
            record.external_id = result.get("external_id")
            record.finished_at = datetime.now()
            self.db.commit()
            return {
                "status": record.status,
                "publish_id": rid,
                "external_id": record.external_id,
                "adapter": pub.name,
                "steps": result.get("steps", []),
            }
        except Exception as e:  # noqa: BLE001 - 发布失败要落记录，不抛出脏状态
            logger.exception("发布失败 publish_id=%s", rid)
            record.status = "failed"
            record.error_message = str(e)[:500]
            record.finished_at = datetime.now()
            self.db.commit()
            return {"status": "failed", "publish_id": rid, "reason": str(e)[:300]}

    def records(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = (
            self.db.query(PublishRecord)
            .order_by(PublishRecord.created_at.desc())
            .limit(limit)
            .all()
        )
        return [
            {
                "id": r.id, "platform": r.platform, "adapter": r.adapter,
                "status": r.status, "external_id": r.external_id,
                "log": json.loads(r.log or "[]"),
                "created_at": r.created_at.strftime("%Y-%m-%dT%H:%M:%S") if r.created_at else None,
            }
            for r in rows
        ]
