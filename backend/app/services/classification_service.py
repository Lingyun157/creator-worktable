"""视频/素材智能标注：特征提取 + 轻量分类头（FR-02）。

设计约束（对应 PRD V1.1 的 6GB 显存硬约束）：
- 默认特征用 Pillow + numpy 提取的确定性视觉特征（颜色直方图、亮度、饱和度、边缘密度），
  无需下载任何模型权重、无需 GPU，CPU 毫秒级，保证毕设演示与测试稳定。
- 分类头是纯 numpy 的线性 Softmax 回归（Linear Probe），支持从已标注数据集训练并持久化，
  这正是 PRD 选型表里的「轻量 MLP / Linear Probe」，且比全量微调更不易过拟合。
- CLIP 作为可选增强：仅当本机已缓存 Chinese-CLIP 权重且显式启用时才加载，绝不联网下载。
- 关键词规则作为 E1 评测的基线方法，与本方法在同一接口下对比。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageFilter

from app.core.errors import not_found, validation_error
from app.core.utils import ensure_dir
from app.db.models import Dataset, DatasetSample

logger = logging.getLogger(__name__)

FEATURE_DIM = 40  # 12 色直方图 + 8 亮度桶 + 4 统计 + 8 纹理 + 8 饱和度桶
KEYWORDS: dict[str, tuple[str, ...]] = {
    "game": ("游戏", "通关", "副本", "竞技", "解说", "电竞", "game", "fps"),
    "ecommerce": ("商品", "购买", "优惠", "测评", "好物", "旗舰店", "price", "shop"),
    "life": ("生活", "日常", "vlog", "美食", "旅行", "探店", "life", "daily"),
    "tech": ("科技", "数码", "测评", "芯片", "ai", "手机", "tech", "review"),
}
VALID_DOMAINS = tuple(KEYWORDS.keys())


# ----------------------------------------------------------------------
# 特征提取
# ----------------------------------------------------------------------

def extract_features(path: str | Path) -> np.ndarray:
    """从图片提取 40 维视觉特征，返回 L2 归一化向量。

    对视频素材，调用方应先抽帧得到图片；这里只处理静态图。
    """
    with Image.open(path) as img:
        img = img.convert("RGB").resize((96, 96))
        arr = np.asarray(img, dtype=np.float32) / 255.0

    feats: list[float] = []
    # 1) RGB 三通道各 4 桶直方图（12 维）
    for c in range(3):
        hist, _ = np.histogram(arr[:, :, c], bins=4, range=(0.0, 1.0))
        total = hist.sum() or 1
        feats.extend((hist / total).tolist())
    # 2) 亮度 8 桶（8 维）
    gray = arr.mean(axis=2)
    hist, _ = np.histogram(gray, bins=8, range=(0.0, 1.0))
    feats.extend((hist / (hist.sum() or 1)).tolist())
    # 3) 亮度统计 4 维：均值/标准差/暗像素占比/亮像素占比
    feats.extend([float(gray.mean()), float(gray.std()), float((gray < 0.25).mean()), float((gray > 0.75).mean())])
    # 4) 纹理 8 维：边缘图的 4 桶直方图 + 边缘密度/均值/标准差/最大值
    edges = np.asarray(Image.fromarray((gray * 255).astype(np.uint8)).filter(ImageFilter.FIND_EDGES), dtype=np.float32) / 255.0
    hist, _ = np.histogram(edges, bins=4, range=(0.0, 1.0))
    feats.extend((hist / (hist.sum() or 1)).tolist())
    feats.extend([float((edges > 0.1).mean()), float(edges.mean()), float(edges.std()), float(edges.max())])
    # 5) 饱和度 8 桶（8 维）
    mx, mn = arr.max(axis=2), arr.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0.0)
    hist, _ = np.histogram(sat, bins=8, range=(0.0, 1.0))
    feats.extend((hist / (hist.sum() or 1)).tolist())

    vec = np.asarray(feats[:FEATURE_DIM], dtype=np.float32)
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


# ----------------------------------------------------------------------
# 轻量线性分类头
# ----------------------------------------------------------------------

@dataclass
class LinearHead:
    """线性 Softmax 回归分类头，weights 形状 (D, C)。"""

    classes: list[str]
    weights: np.ndarray
    bias: np.ndarray

    def predict_proba(self, x: np.ndarray) -> dict[str, float]:
        logits = x @ self.weights + self.bias
        logits = logits - logits.max()
        exp = np.exp(logits)
        probs = exp / exp.sum()
        return {c: float(p) for c, p in zip(self.classes, probs)}

    def to_dict(self) -> dict[str, Any]:
        return {
            "classes": self.classes,
            "weights": self.weights.tolist(),
            "bias": self.bias.tolist(),
            "feature_dim": int(self.weights.shape[0]),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LinearHead":
        return cls(
            classes=list(data["classes"]),
            weights=np.asarray(data["weights"], dtype=np.float32),
            bias=np.asarray(data["bias"], dtype=np.float32),
        )


def train_linear_head(
    features: np.ndarray,
    labels: list[str],
    *,
    epochs: int = 400,
    lr: float = 0.1,
    l2: float = 1e-3,
) -> LinearHead:
    """训练线性 Softmax 分类头。纯 numpy，无 GPU 依赖，样本少时也能快速收敛。"""
    if features.ndim != 2 or len(labels) != features.shape[0]:
        raise validation_error("训练特征与标签数量不一致")
    classes = sorted(set(labels))
    if len(classes) < 2:
        raise validation_error("至少需要两个类别才能训练分类头")
    y = np.asarray([classes.index(v) for v in labels], dtype=np.int64)
    d = features.shape[1]
    c = len(classes)
    w = np.zeros((d, c), dtype=np.float32)
    b = np.zeros(c, dtype=np.float32)
    n = features.shape[0]
    for _ in range(epochs):
        logits = features @ w + b
        logits -= logits.max(axis=1, keepdims=True)
        exp = np.exp(logits)
        probs = exp / exp.sum(axis=1, keepdims=True)
        probs[np.arange(n), y] -= 1
        probs /= n
        gw = features.T @ probs + l2 * w
        gb = probs.sum(axis=0)
        w -= lr * gw
        b -= lr * gb
    return LinearHead(classes=classes, weights=w, bias=b)


# ----------------------------------------------------------------------
# 基线方法与服务
# ----------------------------------------------------------------------

def keyword_baseline(text: str) -> dict[str, float]:
    """E1 基线：按关键词命中数打分，不涉及任何视觉特征。"""
    low = (text or "").lower()
    scores = {d: float(sum(1 for k in kws if k in low)) for d, kws in KEYWORDS.items()}
    total = sum(scores.values())
    if total == 0:
        return {d: 1.0 / len(KEYWORDS) for d in KEYWORDS}
    return {d: s / total for d, s in scores.items()}


class ClassificationService:
    def __init__(self, db: Any = None, model_dir: str | Path | None = None) -> None:
        self.db = db
        self.base_dir = Path(model_dir) if model_dir else Path("data/classification")
        self.head_path = self.base_dir / "head.json"

    # ------------------------------------------------------------------
    # 模型持久化
    # ------------------------------------------------------------------

    def save_head(self, head: LinearHead) -> str:
        ensure_dir(self.base_dir)
        self.head_path.write_text(json.dumps(head.to_dict(), ensure_ascii=False), encoding="utf-8")
        return str(self.head_path)

    def load_head(self) -> LinearHead:
        if not self.head_path.exists():
            raise not_found("尚未训练分类头，请先调用训练接口")
        return LinearHead.from_dict(json.loads(self.head_path.read_text(encoding="utf-8")))

    def has_head(self) -> bool:
        return self.head_path.exists()

    # ------------------------------------------------------------------
    # 从数据集训练
    # ------------------------------------------------------------------

    def train_from_dataset(self, dataset_id: int) -> dict[str, Any]:
        """用数据集里已标注（domain 非空）的样本训练分类头。"""
        if self.db is None:
            raise validation_error("训练需要数据库会话")
        ds = self.db.get(Dataset, dataset_id)
        if ds is None:
            raise not_found("数据集不存在")
        rows = (
            self.db.query(DatasetSample)
            .filter(DatasetSample.dataset_id == dataset_id, DatasetSample.domain != "")
            .all()
        )
        if len(rows) < 4:
            raise validation_error("已标注样本不足，至少需要 4 条带领域标签的样本")
        feats, labels = [], []
        for row in rows:
            p = Path(row.file_path)
            if not p.exists():
                continue
            feats.append(extract_features(p))
            labels.append(row.domain)
        if len(feats) < 4:
            raise validation_error("可用样本文件不足，至少需要 4 个存在的文件")
        x = np.vstack(feats)
        head = train_linear_head(x, labels)
        path = self.save_head(head)
        return {
            "dataset_id": dataset_id,
            "classes": head.classes,
            "sample_count": len(labels),
            "feature_dim": int(x.shape[1]),
            "model_path": path,
        }

    # ------------------------------------------------------------------
    # 标注
    # ------------------------------------------------------------------

    def classify_image(
        self,
        path: str | Path,
        *,
        top_k: int = 3,
        method: str = "model",
        hint: str = "",
    ) -> dict[str, Any]:
        """对单张图片/关键帧标注。method=model 用分类头，baseline 用关键词规则。"""
        if method == "baseline":
            probs = keyword_baseline(hint or Path(path).stem)
        elif method == "model":
            head = self.load_head()
            probs = head.predict_proba(extract_features(path))
        else:
            raise validation_error("method 只能是 model 或 baseline")
        ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[: max(1, top_k)]
        return {
            "labels": [c for c, _ in ranked],
            "scores": {c: round(p, 4) for c, p in ranked},
            "method": method,
            "feature_dim": FEATURE_DIM,
        }

    def classify_video_frames(
        self,
        frame_paths: list[str | Path],
        *,
        top_k: int = 3,
        method: str = "model",
    ) -> dict[str, Any]:
        """多帧投票：逐帧分类后按平均概率聚合，对应 PRD 的采样帧数对比。"""
        if not frame_paths:
            raise validation_error("帧列表不能为空")
        agg = self.classify_image(frame_paths[0], top_k=len(VALID_DOMAINS), method=method)
        probs = dict(agg["scores"])
        for p in frame_paths[1:]:
            one = self.classify_image(p, top_k=len(VALID_DOMAINS), method=method)
            for c, v in one["scores"].items():
                probs[c] = probs.get(c, 0.0) + v
        n = len(frame_paths)
        probs = {c: v / n for c, v in probs.items()}
        ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)[: max(1, top_k)]
        return {
            "labels": [c for c, _ in ranked],
            "scores": {c: round(p, 4) for c, p in ranked},
            "method": method,
            "frame_count": n,
        }
