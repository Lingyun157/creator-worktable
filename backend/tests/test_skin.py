"""自定义皮肤素材接口测试（扫盘 / 上传 / 删除 / 校验）。

注意：``app.core.paths.PROJECT_DIR`` 在测试里仍指向仓库根，直接上传会往真实
``自定义皮肤/`` 写文件。这里把 skin 模块的 PROJECT_DIR monkeypatch 到 tmp_path，
保证测试不污染用户素材。
"""

from __future__ import annotations

from io import BytesIO

from PIL import Image

from tests.conftest import unwrap


def _png_bytes(width: int = 16, height: int = 12) -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (width, height), (255, 120, 190, 255)).save(buf, format="PNG")
    return buf.getvalue()


def test_skin_assets_empty(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.api.v1.skin.PROJECT_DIR", tmp_path)
    data = unwrap(client.get("/api/v1/skin/assets"))
    assert data["dir"] == str(tmp_path / "自定义皮肤")
    assert data["assets"] == {}
    # 目录里自动生成规格速查，用户打开文件夹就能看到尺寸要求
    assert (tmp_path / "自定义皮肤" / "素材规格.md").exists()


def test_skin_upload_replace_and_delete(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.api.v1.skin.PROJECT_DIR", tmp_path)

    uploaded = unwrap(
        client.post(
            "/api/v1/skin/upload",
            data={"slot": "brand-mark"},
            files={"file": ("my-mark.png", _png_bytes(), "image/png")},
        )
    )
    asset = uploaded["assets"]["brand-mark"]
    assert asset["name"] == "brand-mark.png"
    assert asset["url"].startswith("/skin-assets/brand-mark.png?v=")
    assert (asset["width"], asset["height"]) == (16, 12)
    assert unwrap(client.get("/api/v1/skin/assets"))["assets"]["brand-mark"]["size"] > 0

    # 换扩展名覆盖：旧的 .png 必须被清掉，避免同名多版本歧义
    replaced = unwrap(
        client.post(
            "/api/v1/skin/upload",
            data={"slot": "brand-mark"},
            files={"file": ("mark.webp", _png_bytes(8, 8), "image/webp")},
        )
    )
    # 内容仍是 PNG，Pillow 允许；文件名按扩展名落盘，扫描按槽位取第一个
    assert replaced["assets"]["brand-mark"]["name"] in {"brand-mark.png", "brand-mark.webp"}
    assert len(list((tmp_path / "自定义皮肤").glob("brand-mark.*"))) == 1

    deleted = unwrap(client.delete("/api/v1/skin/asset/brand-mark"))
    assert deleted["removed"] == 1
    assert "brand-mark" not in deleted["assets"]


def test_skin_background_slots(client, monkeypatch, tmp_path):
    """两张背景底图槽位必须在白名单里，且按槽位命名能被扫盘识别。"""
    monkeypatch.setattr("app.api.v1.skin.PROJECT_DIR", tmp_path)

    for slot in ("global-bg", "sidebar-bg"):
        uploaded = unwrap(
            client.post(
                "/api/v1/skin/upload",
                data={"slot": slot},
                files={"file": (f"{slot}.png", _png_bytes(), "image/png")},
            )
        )
        assert uploaded["assets"][slot]["url"].startswith(f"/skin-assets/{slot}.png?v=")

    assert set(unwrap(client.get("/api/v1/skin/assets"))["assets"]) == {
        "global-bg",
        "sidebar-bg",
    }


def test_skin_upload_validation(client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.api.v1.skin.PROJECT_DIR", tmp_path)

    cases = [
        {"slot": "../../evil", "file": ("x.png", _png_bytes(), "image/png")},
        {"slot": "hero-rays", "file": ("x.txt", b"not an image", "text/plain")},
        {"slot": "hero-rays", "file": ("x.png", b"not an image", "image/png")},
    ]
    for case in cases:
        res = client.post(
            "/api/v1/skin/upload",
            data={"slot": case["slot"]},
            files={"file": case["file"]},
        )
        assert res.status_code == 422, res.text
        assert res.json()["code"] == 10001

    assert unwrap(client.get("/api/v1/skin/assets"))["assets"] == {}
