"""依赖自检脚本：python scripts/check_deps.py"""

from __future__ import annotations

import importlib
import sys

REQUIRED = [
    ("fastapi", True),
    ("uvicorn", True),
    ("sqlalchemy", True),
    ("alembic", True),
    ("pydantic", True),
    ("pydantic_settings", True),
    ("httpx", True),
    ("websockets", True),
    ("multipart", True),
    ("pytest", False),
]
OPTIONAL = [
    ("PIL", "图片缩略图与封面裁剪"),
    ("redis", "Celery 任务队列（缺失则降级为进程内线程池）"),
    ("celery", "分布式任务队列"),
    ("yt_dlp", "B站/抖音真实解析与下载（缺失则降级模拟模式）"),
    ("faster_whisper", "字幕提取"),
]


def _version(module) -> str:
    return getattr(module, "__version__", "") or ""


def main() -> int:
    print("=" * 62)
    print("必要依赖")
    print("=" * 62)
    missing_required: list[str] = []
    for name, required in REQUIRED:
        try:
            mod = importlib.import_module(name)
            print(f"  [OK]     {name:20} {_version(mod)}")
        except ImportError:
            flag = "[缺失]" if required else "[可选]"
            print(f"  {flag} {name:20}")
            if required:
                missing_required.append(name)

    print()
    print("=" * 62)
    print("可选依赖（缺失时对应功能降级）")
    print("=" * 62)
    for name, purpose in OPTIONAL:
        try:
            mod = importlib.import_module(name)
            print(f"  [OK]     {name:20} {_version(mod):14} {purpose}")
        except ImportError:
            print(f"  [缺失]   {name:20} {'':14} {purpose}")

    print()
    if missing_required:
        print(f"缺少必要依赖：{'、'.join(missing_required)}")
        print("请执行：pip install -r requirements.txt")
        return 1
    print("必要依赖齐全。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
