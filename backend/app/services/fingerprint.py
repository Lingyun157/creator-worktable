"""素材去重指纹：文件大小 + 首尾分片的 SHA256。

不读全文件（PRD 5.1-2 万级素材要求），同时保证同内容文件指纹一致。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK = 4 * 1024 * 1024  # 4MB


def compute_fingerprint(path: str | Path, size: int | None = None) -> str:
    """计算去重指纹；文件不可读时返回空串。"""
    p = Path(path)
    try:
        if size is None:
            size = p.stat().st_size
    except OSError:
        return ""

    hasher = hashlib.sha256()
    hasher.update(str(size).encode())
    try:
        with p.open("rb") as f:
            hasher.update(f.read(CHUNK))
            if size > CHUNK * 2:
                f.seek(-CHUNK, 2)
                hasher.update(f.read(CHUNK))
    except OSError:
        return ""
    return hasher.hexdigest()[:16]


def content_signature(size: int, head_hash: str, tail_hash: str = "") -> str:
    """无文件场景（如查重预演）用签名占位。"""
    return hashlib.sha256(f"{size}:{head_hash}:{tail_hash}".encode()).hexdigest()[:16]
