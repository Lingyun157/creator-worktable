"""数据集服务：素材—标签—来源三元组的构建、划分与导出。

对应 PRD V1.1 的 FR-03（素材检索与数据集构建）与 FR-13（数据集管理与评测支撑）。

设计要点：
- 数据集样本既可从素材库导入（记录 material_id 形成血缘），也可直接录入路径。
- 划分用固定种子 + 确定性排序，保证同一数据集重复划分结果一致（可复现）。
- 导出为 JSONL（每行一个样本），附带 split / labels / 来源 / 血缘字段，可直接用于训练。
- 时间字段由 SQLAlchemy 管理；本服务只处理 JSON 序列化与文件落盘。
"""

from __future__ import annotations

import json
import logging
import random
from pathlib import Path
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.errors import not_found, validation_error
from app.core.utils import ensure_dir
from app.db.models import Dataset, DatasetSample, Material

logger = logging.getLogger(__name__)

VALID_SPLITS = {"train", "test", "unassigned"}
VALID_DOMAINS = {"general", "game", "ecommerce", "life", "tech"}


class DatasetService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # 序列化
    # ------------------------------------------------------------------

    @staticmethod
    def _labels(value: str | None) -> list[str]:
        try:
            data = json.loads(value or "[]")
            return data if isinstance(data, list) else []
        except (ValueError, TypeError):
            return []

    def serialize_sample(self, s: DatasetSample) -> dict[str, Any]:
        return {
            "id": s.id,
            "dataset_id": s.dataset_id,
            "material_id": s.material_id,
            "file_path": s.file_path,
            "media_type": s.media_type,
            "domain": s.domain,
            "labels": self._labels(s.labels),
            "confidence": s.confidence,
            "label_source": s.label_source,
            "source_url": s.source_url,
            "source_type": s.source_type,
            "split": s.split,
            "note": s.note,
            "created_at": s.created_at.strftime("%Y-%m-%dT%H:%M:%S") if s.created_at else None,
        }

    def serialize(self, d: Dataset, *, with_samples: bool = False) -> dict[str, Any]:
        counts = dict(
            self.db.query(DatasetSample.split, func.count(DatasetSample.id))
            .filter(DatasetSample.dataset_id == d.id)
            .group_by(DatasetSample.split)
            .all()
        )
        out: dict[str, Any] = {
            "id": d.id,
            "name": d.name,
            "description": d.description,
            "domain": d.domain,
            "version": d.version,
            "split_seed": d.split_seed,
            "train_ratio": d.train_ratio,
            "export_dir": d.export_dir,
            "sample_count": sum(counts.values()),
            "train_count": counts.get("train", 0),
            "test_count": counts.get("test", 0),
            "unassigned_count": counts.get("unassigned", 0),
            "created_at": d.created_at.strftime("%Y-%m-%dT%H:%M:%S") if d.created_at else None,
            "updated_at": d.updated_at.strftime("%Y-%m-%dT%H:%M:%S") if d.updated_at else None,
        }
        if with_samples:
            out["samples"] = [self.serialize_sample(s) for s in d.samples]
        return out

    # ------------------------------------------------------------------
    # 数据集 CRUD
    # ------------------------------------------------------------------

    def create(
        self,
        name: str,
        *,
        description: str = "",
        domain: str = "general",
        version: str = "v1",
        split_seed: int = 42,
        train_ratio: float = 0.8,
    ) -> dict[str, Any]:
        if not name.strip():
            raise validation_error("数据集名称不能为空")
        if domain not in VALID_DOMAINS:
            raise validation_error(f"领域必须是 {sorted(VALID_DOMAINS)} 之一")
        if not 0.5 <= train_ratio <= 0.9:
            raise validation_error("训练集比例需在 0.5 至 0.9 之间")
        d = Dataset(
            name=name.strip(),
            description=description,
            domain=domain,
            version=version,
            split_seed=split_seed,
            train_ratio=train_ratio,
        )
        self.db.add(d)
        self.db.commit()
        self.db.refresh(d)
        return self.serialize(d)

    def list(self, *, domain: str | None = None) -> list[dict[str, Any]]:
        q = self.db.query(Dataset)
        if domain:
            q = q.filter(Dataset.domain == domain)
        return [self.serialize(d) for d in q.order_by(Dataset.updated_at.desc()).all()]

    def get(self, dataset_id: int) -> Dataset:
        d = self.db.get(Dataset, dataset_id)
        if d is None:
            raise not_found("数据集不存在")
        return d

    def detail(self, dataset_id: int) -> dict[str, Any]:
        return self.serialize(self.get(dataset_id), with_samples=True)

    def update(
        self,
        dataset_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        domain: str | None = None,
        version: str | None = None,
        split_seed: int | None = None,
        train_ratio: float | None = None,
    ) -> dict[str, Any]:
        d = self.get(dataset_id)
        if name is not None:
            if not name.strip():
                raise validation_error("数据集名称不能为空")
            d.name = name.strip()
        if description is not None:
            d.description = description
        if domain is not None:
            if domain not in VALID_DOMAINS:
                raise validation_error(f"领域必须是 {sorted(VALID_DOMAINS)} 之一")
            d.domain = domain
        if version is not None:
            d.version = version
        if split_seed is not None:
            d.split_seed = split_seed
        if train_ratio is not None:
            if not 0.5 <= train_ratio <= 0.9:
                raise validation_error("训练集比例需在 0.5 至 0.9 之间")
            d.train_ratio = train_ratio
        self.db.commit()
        self.db.refresh(d)
        return self.serialize(d)

    def delete(self, dataset_id: int) -> bool:
        d = self.get(dataset_id)
        self.db.delete(d)
        self.db.commit()
        return True

    # ------------------------------------------------------------------
    # 样本管理
    # ------------------------------------------------------------------

    def add_sample(
        self,
        dataset_id: int,
        *,
        file_path: str,
        media_type: str = "image",
        domain: str = "",
        labels: list[str] | None = None,
        confidence: float = 1.0,
        label_source: str = "manual",
        source_url: str | None = None,
        source_type: str = "local",
        material_id: int | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        self.get(dataset_id)
        path = Path(file_path)
        if not path.exists():
            raise validation_error(f"样本文件不存在：{file_path}")
        if label_source not in {"auto", "manual"}:
            raise validation_error("label_source 只能是 auto 或 manual")
        # 血缘：若传入 material_id，校验存在并回填来源
        if material_id is not None:
            m = self.db.get(Material, material_id)
            if m is None:
                raise not_found("关联素材不存在")
            source_url = source_url or m.source_url
            source_type = source_type if source_type != "local" else (m.platform or "local")
        s = DatasetSample(
            dataset_id=dataset_id,
            material_id=material_id,
            file_path=str(path),
            media_type=media_type,
            domain=domain,
            labels=json.dumps(labels or [], ensure_ascii=False),
            confidence=confidence,
            label_source=label_source,
            source_url=source_url,
            source_type=source_type,
            split="unassigned",
            note=note,
        )
        self.db.add(s)
        self.db.commit()
        self.db.refresh(s)
        return self.serialize_sample(s)

    def add_from_materials(self, dataset_id: int, material_ids: list[int]) -> dict[str, Any]:
        """批量从素材库导入，保留 material_id 与来源形成血缘。"""
        self.get(dataset_id)
        if not material_ids:
            raise validation_error("请至少选择一个素材")
        added = 0
        skipped: list[int] = []
        for mid in material_ids:
            m = self.db.get(Material, mid)
            if m is None:
                skipped.append(mid)
                continue
            exists = (
                self.db.query(DatasetSample.id)
                .filter(DatasetSample.dataset_id == dataset_id, DatasetSample.material_id == mid)
                .first()
            )
            if exists:
                skipped.append(mid)
                continue
            self.db.add(
                DatasetSample(
                    dataset_id=dataset_id,
                    material_id=m.id,
                    file_path=m.file_path,
                    media_type=m.media_type,
                    domain="",
                    labels="[]",
                    source_url=m.source_url,
                    source_type=m.platform or "local",
                )
            )
            added += 1
        self.db.commit()
        return {"added": added, "skipped": skipped}

    def update_sample(
        self,
        dataset_id: int,
        sample_id: int,
        *,
        labels: list[str] | None = None,
        domain: str | None = None,
        note: str | None = None,
        confidence: float | None = None,
    ) -> dict[str, Any]:
        s = (
            self.db.query(DatasetSample)
            .filter(DatasetSample.id == sample_id, DatasetSample.dataset_id == dataset_id)
            .first()
        )
        if s is None:
            raise not_found("样本不存在")
        if labels is not None:
            s.labels = json.dumps(labels, ensure_ascii=False)
            s.label_source = "manual"  # 人工修正回流数据集
        if domain is not None:
            s.domain = domain
        if note is not None:
            s.note = note
        if confidence is not None:
            s.confidence = confidence
        self.db.commit()
        self.db.refresh(s)
        return self.serialize_sample(s)

    def delete_sample(self, dataset_id: int, sample_id: int) -> bool:
        s = (
            self.db.query(DatasetSample)
            .filter(DatasetSample.id == sample_id, DatasetSample.dataset_id == dataset_id)
            .first()
        )
        if s is None:
            raise not_found("样本不存在")
        self.db.delete(s)
        self.db.commit()
        return True

    # ------------------------------------------------------------------
    # 划分与导出
    # ------------------------------------------------------------------

    def split(self, dataset_id: int) -> dict[str, Any]:
        """固定种子 8:2 划分，结果确定性可复现。"""
        d = self.get(dataset_id)
        samples = list(d.samples)
        if len(samples) < 2:
            raise validation_error("数据集至少需要 2 条样本才能划分")
        # 先按 id 排序保证初始顺序稳定，再用数据集种子洗牌
        samples.sort(key=lambda s: s.id)
        rng = random.Random(d.split_seed)
        rng.shuffle(samples)
        n_train = max(1, min(len(samples) - 1, int(len(samples) * d.train_ratio)))
        for i, s in enumerate(samples):
            s.split = "train" if i < n_train else "test"
        self.db.commit()
        return {
            "dataset_id": dataset_id,
            "seed": d.split_seed,
            "train_ratio": d.train_ratio,
            "train_count": n_train,
            "test_count": len(samples) - n_train,
        }

    def export(self, dataset_id: int, output_dir: str | None = None) -> dict[str, Any]:
        """导出 JSONL：train.jsonl / test.jsonl / manifest.json。"""
        d = self.get(dataset_id)
        samples = list(d.samples)
        unassigned = [s for s in samples if s.split == "unassigned"]
        if unassigned:
            raise validation_error(f"还有 {len(unassigned)} 条样本未划分，请先执行划分")
        target = Path(output_dir) if output_dir else (
            Path(d.export_dir) if d.export_dir else None
        )
        if target is None:
            from app.core.config import config

            target = Path(config.data_dir) / "datasets" / f"dataset_{d.id}_{d.version}"
        ensure_dir(target)
        manifest: dict[str, Any] = {
            "dataset_id": d.id,
            "name": d.name,
            "domain": d.domain,
            "version": d.version,
            "split_seed": d.split_seed,
            "train_ratio": d.train_ratio,
            "counts": {"train": 0, "test": 0},
            "files": {},
        }
        for split in ("train", "test"):
            rows = [s for s in samples if s.split == split]
            path = target / f"{split}.jsonl"
            with path.open("w", encoding="utf-8") as f:
                for s in rows:
                    record = self.serialize_sample(s)
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
            manifest["counts"][split] = len(rows)
            manifest["files"][split] = str(path)
        manifest_path = target / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        d.export_dir = str(target)
        self.db.commit()
        return manifest

    def stats(self) -> dict[str, Any]:
        dataset_count = self.db.query(func.count(Dataset.id)).scalar() or 0
        sample_count = self.db.query(func.count(DatasetSample.id)).scalar() or 0
        by_domain = dict(
            self.db.query(Dataset.domain, func.count(Dataset.id)).group_by(Dataset.domain).all()
        )
        by_split = dict(
            self.db.query(DatasetSample.split, func.count(DatasetSample.id))
            .group_by(DatasetSample.split)
            .all()
        )
        return {
            "dataset_count": dataset_count,
            "sample_count": sample_count,
            "by_domain": by_domain,
            "by_split": by_split,
        }
