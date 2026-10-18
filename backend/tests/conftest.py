"""pytest 全局夹具。

关键点：必须在导入任何 app 模块之前设置环境变量，因为 `app.core.config.config`
是模块级单例。这里使用临时数据目录，避免污染真实运行数据。
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

import pytest

# --------------------------------------------------------------------------
# 环境准备（必须早于 app 导入）
# --------------------------------------------------------------------------

_TMP_ROOT = Path(tempfile.mkdtemp(prefix="worktable_test_"))
_DATA_DIR = _TMP_ROOT / "data"
_DOWNLOAD_DIR = _TMP_ROOT / "materials"
_TOOLS_DIR = _TMP_ROOT / "tools_output"

os.environ["WORKTABLE_DATA_DIR"] = str(_DATA_DIR)
os.environ["WORKTABLE_DEFAULT_DOWNLOAD_DIR"] = str(_DOWNLOAD_DIR)
os.environ["WORKTABLE_TASK_BROKER"] = "inline"  # 测试不依赖 Redis
os.environ["WORKTABLE_MAX_CONCURRENT"] = "2"
os.environ["WORKTABLE_FFMPEG_PATH"] = ""  # 显式不依赖本机 ffmpeg
os.environ["WORKTABLE_YTDLP_PATH"] = ""
os.environ["WORKTABLE_MOCK_MODE"] = "true"  # 测试不下发真实网络请求
# 禁止按需下载语音识别模型：未缓存的模型会让整套测试挂到几十分钟（实测 43 分钟）
os.environ["WORKTABLE_ALLOW_MODEL_DOWNLOAD"] = "false"
os.environ["WORKTABLE_DEBUG"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import config  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    """带 lifespan 的测试客户端（触发建表与种子数据）。"""
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def _cleanup_tmp():
    yield
    shutil.rmtree(_TMP_ROOT, ignore_errors=True)


@pytest.fixture(scope="session")
def tmp_root() -> Path:
    return _TMP_ROOT


@pytest.fixture(scope="session")
def download_dir() -> Path:
    _DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return _DOWNLOAD_DIR


@pytest.fixture(scope="session", autouse=True)
def _set_tool_output_dir(client):
    """把工具输出目录指到临时目录。"""
    client.put("/api/v1/settings", json={"tools.output_dir": str(_TOOLS_DIR)})
    return _TOOLS_DIR


# --------------------------------------------------------------------------
# 辅助函数
# --------------------------------------------------------------------------


def unwrap(response, expected_code: int = 0) -> dict:
    """校验统一响应体并返回 data。"""
    assert response.status_code < 500, f"HTTP {response.status_code}: {response.text[:400]}"
    body = response.json()
    assert body.get("code") == expected_code, f"期望 code={expected_code}，实际 {body}"
    return body["data"]


def make_media_file(directory: Path, name: str, content: bytes | None = None) -> Path:
    """生成一个用于测试的占位媒体文件（内容可复现，便于指纹比对）。"""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_bytes(content if content is not None else b"worktable-test-payload-" + name.encode())
    return path


@pytest.fixture(scope="session")
def sample_file(tmp_root: Path) -> Path:
    return make_media_file(tmp_root / "samples", "示例视频.mp4")


@pytest.fixture(scope="session")
def sample_image(tmp_root: Path) -> Path:
    return make_media_file(tmp_root / "samples", "示例封面.jpg")
