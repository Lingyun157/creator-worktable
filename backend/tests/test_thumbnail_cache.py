"""素材缩略图缓存回归测试。

历史 bug：缓存文件名只有 id + 尺寸（mat_{id}_{w}x{h}.jpg），素材删除后
SQLite 复用自增 id，新素材直接命中上一批残留的缩略图 —— 表现为几个不相干
的视频共用一张封面、卡片(480x270)与详情(720x480)尺寸不同时对不上。

这里把「缓存键绑定源文件指纹」「静态封面按图片缩放」「删除清缓存」钉死。
"""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace

from app.core.config import config
from app.services import media as media_service
from tests.conftest import make_media_file, unwrap


def _wait_task(client, task_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        last = unwrap(client.get(f"/api/v1/tasks/{task_id}"))
        if last["status"] in {"success", "failed", "canceled"}:
            return last
        time.sleep(0.15)
    raise AssertionError(f"任务 {task_id} 未在 {timeout}s 内结束：{last}")


def _import_files(client, paths: list[str]) -> dict:
    payload = {"paths": paths, "mode": "copy", "tags": ["缓存测试"], "skip_duplicate": False}
    resp = client.post("/api/v1/materials/import", json=payload)
    assert resp.status_code == 202, resp.text
    data = unwrap(resp)
    task = _wait_task(client, data["task_ids"][0])
    assert task["status"] == "success", task
    return task


def _material(*, mid: int, file_path: str, cover_path: str | None = None,
              cover_url: str | None = None, media_type: str = "video") -> SimpleNamespace:
    return SimpleNamespace(
        id=mid, file_path=file_path, cover_path=cover_path,
        cover_url=cover_url, media_type=media_type,
    )


# --------------------------------------------------------------------------
# 缓存键：绑定源文件，id 复用也不串图
# --------------------------------------------------------------------------


def test_cache_key_differs_across_reused_id(tmp_root):
    """同一个 id、不同源文件（id 被新素材复用）必须产生不同缓存路径。"""
    a = make_media_file(tmp_root / "key_a", "old.mp4", b"old-video-content")
    b = make_media_file(tmp_root / "key_b", "new.mp4", b"new-video-content")

    old = media_service.thumbnail_cache_file(_material(mid=1, file_path=str(a)), 480, 270)
    reused = media_service.thumbnail_cache_file(_material(mid=1, file_path=str(b)), 480, 270)
    assert old != reused, "id 复用后缓存键必须变化，否则会命中旧素材的残留封面"


def test_cache_key_changes_when_source_file_changes(tmp_root):
    """同一素材源文件被改写（size/mtime 变）后缓存自动失效。"""
    src = make_media_file(tmp_root / "key_change", "clip.mp4", b"short")
    m = _material(mid=2, file_path=str(src))
    first = media_service.thumbnail_cache_file(m, 480, 270)

    src.write_bytes(b"a" * 4096)  # 内容变长，size 与 mtime 都变
    second = media_service.thumbnail_cache_file(m, 480, 270)
    assert first != second


def test_cache_key_stable_and_size_aware(tmp_root):
    """参数不变时键稳定（能命中缓存）；尺寸不同则是不同缓存（互不覆盖）。"""
    src = make_media_file(tmp_root / "key_stable", "clip.mp4", b"content")
    m = _material(mid=3, file_path=str(src))
    card = media_service.thumbnail_cache_file(m, 480, 270)
    assert card == media_service.thumbnail_cache_file(m, 480, 270)
    detail = media_service.thumbnail_cache_file(m, 720, 480)
    assert card != detail
    assert card.name.startswith("mat_3_") and card.name.endswith("480x270.jpg")


# --------------------------------------------------------------------------
# 源类型：cover_path 是静态图时必须按 image 走 Pillow
# --------------------------------------------------------------------------


def test_static_cover_uses_pillow(tmp_root):
    cover = make_media_file(tmp_root / "cover", "cover.jpg", b"jpeg-bytes")
    video = make_media_file(tmp_root / "cover", "clip.mp4", b"video-bytes")
    m = _material(mid=4, file_path=str(video), cover_path=str(cover))
    source, src_type = media_service.thumbnail_source(m)
    assert source == cover
    assert src_type == "image", "静态封面不能送进 ffmpeg 做 -ss 抽帧"


def test_video_without_cover_uses_video_type(tmp_root):
    video = make_media_file(tmp_root / "nocover", "clip.mp4", b"video-bytes")
    m = _material(mid=5, file_path=str(video), cover_path=None)
    source, src_type = media_service.thumbnail_source(m)
    assert source == video
    assert src_type == "video"


# --------------------------------------------------------------------------
# 删除清理：按 id 清缓存，不误伤其它素材
# --------------------------------------------------------------------------


def test_purge_thumbnail_cache_by_id():
    cache = config.thumbnail_path
    own = [cache / f"mat_99001_{tag}.jpg" for tag in ("a_480x270", "b_720x480")]
    other = cache / "mat_99002_x_480x270.jpg"
    for p in own + [other]:
        p.write_bytes(b"cache")
    try:
        media_service.purge_thumbnail_cache(99001)
        assert all(not p.exists() for p in own)
        assert other.exists(), "不能误删其它素材的缓存"
    finally:
        for p in own + [other]:
            p.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# 端点集成：卡片与详情各自独立缓存但都来自当前素材；删除后缓存被清
# --------------------------------------------------------------------------


def test_endpoint_uses_fingerprinted_cache_and_purges_on_delete(client, tmp_root, monkeypatch):
    """用假的抽帧函数把「源文件路径」写进缓存，验证缓存确实按素材隔离。"""
    def fake_thumb(source, target, w, h, override, media_type):
        Path(target).write_text(f"frame-of:{source}", encoding="utf-8")
        return True

    monkeypatch.setattr(media_service, "make_thumbnail", fake_thumb)

    src = make_media_file(tmp_root / "ep", "隔离素材.mp4", b"ep-content")
    task = _import_files(client, [str(src)])
    mid = task["result"]["material_ids"][0]

    # 清掉该 id 可能存在的历史缓存，保证从零开始
    media_service.purge_thumbnail_cache(mid)

    card = client.get(f"/api/v1/materials/{mid}/thumbnail", params={"w": 480, "h": 270})
    detail = client.get(f"/api/v1/materials/{mid}/thumbnail", params={"w": 720, "h": 480})
    assert card.status_code == 200 and detail.status_code == 200
    # 两个尺寸是独立缓存文件，但都来自当前素材（不会是别的素材的残留帧）
    assert b"frame-of:" in card.content
    assert b"frame-of:" in detail.content

    # 命中缓存（第二次请求仍是同一份内容）
    again = client.get(f"/api/v1/materials/{mid}/thumbnail", params={"w": 480, "h": 270})
    assert again.content == card.content

    before = list(config.thumbnail_path.glob(f"mat_{mid}_*.jpg"))
    assert len(before) >= 2, "卡片与详情应各自缓存"

    # 删除素材后缩略图缓存必须清空，避免 id 复用时串图
    unwrap(client.delete(f"/api/v1/materials/{mid}"))
    assert not list(config.thumbnail_path.glob(f"mat_{mid}_*.jpg"))
