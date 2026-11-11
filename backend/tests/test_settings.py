"""设置与存储接口测试（docs/API.md 第十五章）。"""

from __future__ import annotations

from tests.conftest import unwrap


def test_get_settings_has_defaults(client):
    data = unwrap(client.get("/api/v1/settings"))
    for key in (
        "storage.download_dir",
        "storage.organize_by_platform",
        "download.default_quality",
        "download.max_concurrent",
        "download.retry_times",
        "download.naming_template",
        "tools.ffmpeg_path",
        "backup.default_target",
        "system.theme",
        "system.skin",
        "compliance.disclaimer_accepted",
    ):
        assert key in data, f"缺少设置项 {key}"
    assert data["_meta"]["customized"] is not None


def test_update_settings(client):
    original = unwrap(client.get("/api/v1/settings"))["download.max_concurrent"]
    updated = unwrap(client.put("/api/v1/settings", json={"download.max_concurrent": 5, "system.theme": "dark"}))
    assert updated["download.max_concurrent"] == 5
    assert updated["system.theme"] == "dark"
    assert "download.max_concurrent" in updated["_meta"]["customized"]

    # 再次读取应持久化
    again = unwrap(client.get("/api/v1/settings"))
    assert again["download.max_concurrent"] == 5

    # 传 null 恢复默认值
    restored = unwrap(client.put("/api/v1/settings", json={"download.max_concurrent": None, "system.theme": None}))
    assert restored["download.max_concurrent"] == original
    assert restored["system.theme"] == "light"

    # 皮肤预设：可切换、可持久化、传 null 回到默认预设
    skinned = unwrap(client.put("/api/v1/settings", json={"system.skin": "native"}))
    assert skinned["system.skin"] == "native"
    assert unwrap(client.get("/api/v1/settings"))["system.skin"] == "native"
    assert unwrap(client.put("/api/v1/settings", json={"system.skin": "custom"}))["system.skin"] == "custom"
    assert unwrap(client.put("/api/v1/settings", json={"system.skin": None}))["system.skin"] == "aemeath"


def test_update_settings_validation(client):
    unknown = client.put("/api/v1/settings", json={"not.a.real.key": 1})
    assert unknown.status_code == 422
    assert unknown.json()["code"] == 10001

    too_large = client.put("/api/v1/settings", json={"download.max_concurrent": 99})
    assert too_large.status_code == 422

    negative = client.put("/api/v1/settings", json={"download.retry_times": -1})
    assert negative.status_code == 422

    bad_enum = client.put("/api/v1/settings", json={"system.theme": "neon"})
    assert bad_enum.status_code == 422

    bad_skin = client.put("/api/v1/settings", json={"system.skin": "cyberpunk"})
    assert bad_skin.status_code == 422


def test_reset_settings(client):
    client.put("/api/v1/settings", json={"download.retry_delay": 9})
    reset = unwrap(client.post("/api/v1/settings/reset", json={"keys": ["download.retry_delay"]}))
    assert reset["download.retry_delay"] == 3

    all_reset = unwrap(client.post("/api/v1/settings/reset", json={"keys": []}))
    assert all_reset["download.max_concurrent"] == 3


def test_storage_validate(client, tmp_root):
    target = tmp_root / "new-storage-dir"
    data = unwrap(client.post("/api/v1/settings/storage/validate", json={"path": str(target), "create": True}))
    assert data["exists"] is True
    assert data["created"] is True
    assert data["writable"] is True
    assert data["is_dir"] is True
    assert data["free_space"] is None or data["free_space"] > 0
    assert target.exists()

    bad = client.post("/api/v1/settings/storage/validate", json={"path": "", "create": False})
    assert bad.status_code == 422
    assert bad.json()["code"] == 10001

    nonexistent = client.post(
        "/api/v1/settings/storage/validate", json={"path": str(tmp_root / "no_such_dir"), "create": False}
    )
    data = unwrap(nonexistent)
    assert data["writable"] is False or data["error"]


def test_storage_stats(client):
    data = unwrap(client.get("/api/v1/settings/storage/stats"))
    assert data["library_count"] >= 0
    assert data["library_size"] >= 0
    assert "disk" in data
    assert data["disk"]["total"] >= 0
    assert "by_platform" in data and "by_media_type" in data
    assert isinstance(data["by_category"], list)


def test_cleanup_dry_run_then_execute(client):
    dry = unwrap(
        client.post(
            "/api/v1/settings/cleanup",
            json={"targets": ["temp", "cache", "orphan_db", "old_tasks"], "dry_run": True},
        )
    )
    assert dry["dry_run"] is True
    assert isinstance(dry["items"], list)
    targets = {i["target"] for i in dry["items"]}
    assert targets <= {"temp", "cache", "orphan_db", "old_tasks", "missing_files", "duplicates"}
    assert dry["total_count"] >= 0

    executed = unwrap(
        client.post("/api/v1/settings/cleanup", json={"targets": ["temp", "cache"], "dry_run": False})
    )
    assert executed["dry_run"] is False


def test_naming_preview(client):
    data = unwrap(
        client.get(
            "/api/v1/settings/naming-preview",
            params={
                "template": "{date}_{title}-{author}-{quality}",
                "title": "3分钟看懂量子纠缠",
                "author": "科普小王",
                "quality": "1080p",
                "date": "20261003",
            },
        )
    )
    assert data["valid"] is True
    assert "3分钟看懂量子纠缠" in data["filename"]
    assert "科普小王" in data["filename"]
    assert "1080p" in data["filename"]

    unknown = unwrap(
        client.get(
            "/api/v1/settings/naming-preview",
            params={"template": "{title}-{unknown_placeholder}", "title": "测试"},
        )
    )
    assert "unknown_placeholder" in unknown["unknown_placeholders"]

    illegal = unwrap(
        client.get("/api/v1/settings/naming-preview", params={"template": "{title}", "title": "非法/字符:测试*"})
    )
    assert illegal["illegal_chars_removed"]
