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
            # size > CHUNK 即读尾部：4MB<size<=8MB 时首尾必然重叠，
            # 此时首+尾实际覆盖整个文件，可保证尾部差异进入指纹。
            # （旧条件 size > CHUNK*2 会让 4~8MB 文件只哈希前 4MB，
            #   头部相同尾部不同的文件被判为重复，合并删除有数据丢失风险）
            if size > CHUNK:
                f.seek(-CHUNK, 2)
                hasher.update(f.read(CHUNK))
    except OSError:
        return ""
    return hasher.hexdigest()[:16]


def content_signature(size: int, head_hash: str, tail_hash: str = "") -> str:
    """无文件场景（如查重预演）用签名占位。"""
    return hashlib.sha256(f"{size}:{head_hash}:{tail_hash}".encode()).hexdigest()[:16]
