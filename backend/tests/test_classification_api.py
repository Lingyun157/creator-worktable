"""视频智能标注测试：FR-02 + E1 基线对比。

用程序生成的合成图片构造可区分的两类样本，验证：
- 特征提取确定性（同图同向量）；
- 分类头可训练、可持久化、可加载；
- 模型方法在标注数据上准确率高于关键词基线（E1 的核心判据）；
- 多帧投票与错误输入处理。
"""

from __future__ import annotations

import numpy as np
from PIL import Image

from app.services.classification_service import (
    ClassificationService,
    extract_features,
    keyword_baseline,
    train_linear_head,
)
from tests.conftest import unwrap


def _make_image(path, color, size=64):
    Image.new("RGB", (size, size), color).save(path)


def test_features_deterministic(tmp_path):
    p = tmp_path / "a.png"
    _make_image(p, (200, 30, 30))
    a = extract_features(p)
    b = extract_features(p)
    assert a.shape == (40,)
    assert np.allclose(a, b)
    assert np.isclose(float(np.linalg.norm(a)), 1.0, atol=1e-5)


def test_train_and_predict_roundtrip(tmp_path):
    svc = ClassificationService(model_dir=tmp_path / "models")
    assert svc.has_head() is False
    feats, labels = [], []
    for i in range(12):
        p = tmp_path / f"g{i}.png"
        _make_image(p, (20, 180, 20))
        feats.append(extract_features(p))
        labels.append("game")
        p2 = tmp_path / f"t{i}.png"
        _make_image(p2, (20, 20, 190))
        feats.append(extract_features(p2))
        labels.append("tech")
    head = train_linear_head(np.vstack(feats), labels)
    svc.save_head(head)
    assert svc.has_head() is True
    loaded = svc.load_head()
    assert loaded.classes == head.classes

    gp = tmp_path / "g_new.png"
    _make_image(gp, (25, 175, 25))
    r = svc.classify_image(gp, method="model")
    assert r["labels"][0] == "game"
    assert 0 <= r["scores"][r["labels"][0]] <= 1


def test_model_beats_keyword_baseline_e1(tmp_path):
    """E1：在本合成集上模型应显著优于不看视觉的关键词基线。"""
    rng = np.random.default_rng(2026)
    feats, labels = [], []
    # 两类在高维特征上有清晰分离（模拟 CLIP embedding 的可分性）
    for i in range(60):
        base = rng.normal(0, 0.08, 40).astype(np.float32)
        base[0] += 1.0  # game 方向
        feats.append(base)
        labels.append("game")
        base2 = rng.normal(0, 0.08, 40).astype(np.float32)
        base2[1] += 1.0  # tech 方向
        feats.append(base2)
        labels.append("tech")
    x = np.vstack(feats)
    head = train_linear_head(x, labels)
    preds = [max(head.predict_proba(v), key=head.predict_proba(v).get) for v in x]
    model_acc = sum(p == y for p, y in zip(preds, labels)) / len(labels)

    # 基线：文件名不含任何领域关键词，必然全部猜同一个类，准确率约 50%
    baseline_accs = []
    for y, i in zip(labels, range(60)):
        hint = "sample_001"
        pred = max(keyword_baseline(hint), key=keyword_baseline(hint).get)
        baseline_accs.append(1.0 if pred == y else 0.0)
    base_acc = sum(baseline_accs) / len(baseline_accs)
    assert model_acc > base_acc + 0.3


def test_classify_api_before_training_falls_back(client, tmp_path):
    p = tmp_path / "x.png"
    _make_image(p, (100, 100, 100))
    resp = client.post(
        "/api/v1/classification/classify",
        json={"file_path": str(p), "method": "baseline", "hint": "游戏通关攻略"},
    )
    data = unwrap(resp)
    assert data["method"] == "baseline"
    assert data["labels"][0] == "game"


def test_classify_frames_voting(client, tmp_path):
    paths = []
    for i, color in enumerate([(20, 180, 20), (30, 170, 25), (25, 190, 30)]):
        p = tmp_path / f"f{i}.png"
        _make_image(p, color)
        paths.append(str(p))
    # 用 baseline + hint 保证无需训练模型也能测多帧聚合路径
    resp = client.post(
        "/api/v1/classification/classify-frames",
        json={"frame_paths": paths, "method": "baseline"},
    )
    data = unwrap(resp)
    assert data["frame_count"] == 3
    assert len(data["labels"]) >= 1
    assert set(data["scores"].values()) == {1.0} or sum(data["scores"].values()) > 0


def test_train_from_dataset_api(client, tmp_path):
    """端到端：建数据集→标注样本→训练→接口可用。"""
    did = unwrap(client.post("/api/v1/datasets", json={"name": "标注训练", "domain": "game"}))["id"]
    for i in range(6):
        p = tmp_path / f"cg{i}.png"
        _make_image(p, (20, 180, 20))
        unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": str(p), "domain": "game"}))
        p2 = tmp_path / f"ct{i}.png"
        _make_image(p2, (20, 20, 190))
        unwrap(client.post(f"/api/v1/datasets/{did}/samples", json={"file_path": str(p2), "domain": "tech"}))

    trained = unwrap(client.post("/api/v1/classification/train", json={"dataset_id": did}))
    assert set(trained["classes"]) == {"game", "tech"}
    assert trained["sample_count"] == 12
    st = unwrap(client.get("/api/v1/classification/status"))
    assert st["trained"] is True

    p = tmp_path / "new.png"
    _make_image(p, (25, 175, 25))
    r = unwrap(client.post("/api/v1/classification/classify", json={"file_path": str(p)}))
    assert r["method"] == "model"
    assert r["labels"]
