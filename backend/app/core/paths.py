"""统一的路径解析：同时支持「源码运行」与「PyInstaller 打包后的 exe」。

两类目录必须严格区分，否则打包后会出现「数据写进临时解包目录、退出即丢失」：

* **只读资源目录**（``BUNDLE_DIR``）：前端构建产物、内置知识库、Remotion 模板等。
  PyInstaller 冻结态指向 ``sys._MEIPASS``（onedir 模式下即 ``exe 同级/_internal``），
  进程退出后可能被清理，**禁止在此写入任何数据**。
* **可写运行目录**（``RUNTIME_DIR``）：数据库、下载素材、日志、缓存。
  冻结态指向 **exe 自身所在目录**，用户可见、可备份、可迁移。
"""

from __future__ import annotations

import sys
from pathlib import Path

#: 是否运行在 PyInstaller 冻结环境中
FROZEN: bool = bool(getattr(sys, "frozen", False))


def _bundle_dir() -> Path:
    """只读资源根目录。"""
    if FROZEN:
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent
    # app/core/paths.py -> app -> backend -> 项目根
    return Path(__file__).resolve().parents[3]


def _runtime_dir() -> Path:
    """可写根目录。冻结态为 exe 所在目录，开发态为项目根。"""
    if FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[3]


BUNDLE_DIR: Path = _bundle_dir()
RUNTIME_DIR: Path = _runtime_dir()

#: 后端源码根目录。冻结态与 RUNTIME_DIR 合并（数据、.env 都放在 exe 旁边）。
BACKEND_DIR: Path = RUNTIME_DIR if FROZEN else RUNTIME_DIR / "backend"

#: 项目根目录（开发态是仓库根；冻结态等价于 exe 目录）。
PROJECT_DIR: Path = RUNTIME_DIR

#: 前端构建产物目录。打包后位于只读资源目录下的 ``web/``。
def frontend_dist() -> Path:
    if FROZEN:
        return BUNDLE_DIR / "web"
    return PROJECT_DIR / "frontend" / "dist"


#: 随包分发的外部可执行文件目录（ffmpeg / node 等）。
def bundled_bin_dir() -> Path:
    return BUNDLE_DIR / "bin"


def resolve_external(name: str, *extra_candidates: str) -> str | None:
    """按「随包 → PATH → 指定候选路径」的顺序解析外部可执行文件。

    Args:
        name: 可执行文件名（不含扩展名），如 ``ffmpeg``。
        *extra_candidates: 额外的绝对路径候选（历史遗留安装位置等）。

    Returns:
        可执行文件绝对路径；全部未命中返回 ``None``。
    """
    import os
    import shutil

    # Windows 上 npm / npx 是 .cmd，需要一并尝试
    if os.name == "nt":
        exts = (".exe", ".cmd", ".bat", "")
    else:
        exts = ("",)

    candidates: list[Path] = []
    for directory in (bundled_bin_dir(), RUNTIME_DIR / "bin" if FROZEN else None):
        if directory is None:
            continue
        for ext in exts:
            candidates.append(directory / f"{name}{ext}")

    for path in candidates:
        if path.is_file():
            return str(path)

    found = shutil.which(name)
    if found:
        return found

    for raw in extra_candidates:
        if Path(raw).is_file():
            return raw
    return None
