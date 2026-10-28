"""工作台知识库：给 Agent 用的本地 RAG 检索。

为什么不用向量库
----------------
工作台的说明书总量很小（几万字），而且用户机器上不一定有条件跑 embedding
模型。中文场景下「字二元组 + BM25」的召回率已经足够好，还能做到：
零依赖、零下载、毫秒级、结果可解释（能看到命中了哪段）。真正需要语义
泛化的场景，模型可以改用自己的措辞多查几次——所以这里还提供了
`search_knowledge` 工具让模型自主检索。

检索单元是「段落块」：以二级/三级标题为界切分，块内保留标题路径，
这样返回给模型的片段自带上下文，不必再拼接。
"""

from __future__ import annotations

import math
import re
import threading
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"

# 单块最大字符数：太小丢上下文，太大稀释关键词权重
MAX_CHUNK_CHARS = 900
# 相邻块之间的重叠字符数，避免答案正好被切在边界
CHUNK_OVERLAP = 80

_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_WORD = re.compile(r"[a-z0-9_]+")


def _tokenize(text: str) -> list[str]:
    """中文按字二元组切分，英文/数字按词切分。

    单字也保留：查「帧」「码率」这类短词时二元组可能切不出来。
    """
    low = (text or "").lower()
    tokens: list[str] = []
    for word in _WORD.findall(low):
        if len(word) > 1:
            tokens.append(word)
    for match in _CJK.finditer(low):
        tokens.append(match.group(0))

    chars = [m.group(0) for m in _CJK.finditer(low)]
    for i in range(len(chars) - 1):
        tokens.append(chars[i] + chars[i + 1])
    return tokens


@dataclass(slots=True)
class Chunk:
    doc: str          # 文件名
    title: str        # 文档标题（一级标题）
    heading: str      # 所属最小标题
    path: str         # 标题层级路径，如「创作工具 / 补帧 interpolate」
    text: str         # 正文（不含标题行）
    tokens: Counter[str] = field(default_factory=Counter)
    length: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc": self.doc,
            "title": self.title,
            "path": self.path,
            "text": self.text,
            "score": 0.0,
        }


class KnowledgeBase:
    """本地 Markdown 知识库，带 mtime 缓存。"""

    _lock = threading.Lock()
    _cache: dict[str, Any] = {"stamp": None, "chunks": [], "docs": []}

    def __init__(self, extra_dirs: Iterable[Path | str] | None = None) -> None:
        self.extra_dirs = [Path(p) for p in (extra_dirs or []) if str(p).strip()]

    # ---------- 对外 ----------

    def docs(self) -> list[dict[str, Any]]:
        """知识库文档清单（给前端展示 / 模型判断有哪些资料）。"""
        chunks = self._chunks()
        seen: dict[str, dict[str, Any]] = {}
        for chunk in chunks:
            item = seen.setdefault(
                chunk.doc,
                {"doc": chunk.doc, "title": chunk.title, "chunks": 0, "chars": 0},
            )
            item["chunks"] += 1
            item["chars"] += len(chunk.text)
        return sorted(seen.values(), key=lambda x: x["doc"])

    def search(self, query: str, *, top_k: int = 4, max_chars: int = 2400) -> list[dict[str, Any]]:
        """BM25 检索，返回带分数的片段。

        分数做了归一化（除以最高分），方便上层做阈值过滤；同时保留原始
        分数在 `raw_score` 里便于调试。
        """
        query = (query or "").strip()
        if not query:
            return []
        chunks = self._chunks()
        if not chunks:
            return []

        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        q_counts = Counter(q_tokens)
        # 去重后的词用于算 idf，重复词只在 q_counts 里体现权重
        unique = list(q_counts)

        total = len(chunks)
        avg_len = sum(c.length for c in chunks) / max(total, 1) or 1.0
        df = Counter()
        for token in unique:
            df[token] = sum(1 for c in chunks if token in c.tokens)

        k1, b = 1.5, 0.75
        scored: list[tuple[float, Chunk]] = []
        for chunk in chunks:
            score = 0.0
            for token in unique:
                tf = chunk.tokens.get(token, 0)
                if not tf:
                    continue
                idf = math.log(1 + (total - df[token] + 0.5) / (df[token] + 0.5))
                denom = tf + k1 * (1 - b + b * chunk.length / avg_len)
                score += idf * (tf * (k1 + 1)) / denom * (1 + 0.35 * (q_counts[token] - 1))
            if score > 0:
                # 命中小标题/标题路径额外加权：问「补帧」时补帧章节必须排前面
                head = _tokenize(chunk.path)
                hit = sum(1 for t in unique if t in head)
                if hit:
                    score *= 1 + 0.25 * min(hit, 4)
                scored.append((score, chunk))

        scored.sort(key=lambda x: x[0], reverse=True)

        results: list[dict[str, Any]] = []
        used = 0
        top_score = scored[0][0] if scored else 1.0
        for score, chunk in scored[: max(1, top_k * 2)]:
            if len(results) >= top_k:
                break
            if used + len(chunk.text) > max_chars and results:
                continue
            payload = chunk.to_dict()
            payload["score"] = round(score / top_score, 3)
            payload["raw_score"] = round(score, 3)
            results.append(payload)
            used += len(chunk.text)
        return results

    def context(self, query: str, *, top_k: int = 4, max_chars: int = 2400) -> str:
        """把检索结果拼成可直接塞进系统提示的文本。"""
        hits = self.search(query, top_k=top_k, max_chars=max_chars)
        if not hits:
            return ""
        blocks = []
        for i, hit in enumerate(hits, start=1):
            blocks.append(f"[资料{i}｜{hit['path']}｜{hit['doc']}]\n{hit['text']}")
        return "\n\n".join(blocks)

    def outline(self, *, max_chars: int = 1600) -> str:
        """全部文档的标题骨架，给模型一个「这本手册有什么」的全局视图。"""
        paths: list[str] = []
        for chunk in self._chunks():
            if chunk.path and chunk.path not in paths:
                paths.append(chunk.path)
        # 有子章节的父级标题不再单列，否则骨架里全是空壳
        leaves = [p for p in paths if not any(other != p and other.startswith(p + " / ") for other in paths)]
        text = "\n".join(f"- {p}" for p in leaves)
        return text[:max_chars]

    # ---------- 内部 ----------

    def _chunks(self) -> list[Chunk]:
        stamp = self._stamp()
        with self._lock:
            if self._cache["stamp"] == stamp:
                return self._cache["chunks"]

        chunks: list[Chunk] = []
        for path in self._files():
            try:
                raw = path.read_text(encoding="utf-8")
            except OSError:
                continue
            chunks.extend(_split_markdown(raw, doc=path.name))

        for chunk in chunks:
            tokens = _tokenize(chunk.heading + " " + chunk.text)
            chunk.tokens = Counter(tokens)
            chunk.length = max(len(tokens), 1)

        with self._lock:
            self._cache = {"stamp": stamp, "chunks": chunks, "docs": []}
        return chunks

    def _files(self) -> list[Path]:
        files: list[Path] = []
        if KNOWLEDGE_DIR.is_dir():
            files.extend(sorted(KNOWLEDGE_DIR.glob("*.md")))
        for directory in self.extra_dirs:
            try:
                if directory.is_dir():
                    files.extend(sorted(directory.glob("*.md")))
            except OSError:
                continue
        # 去重（同一文件被多个目录覆盖时只留一份）
        unique: dict[str, Path] = {}
        for path in files:
            try:
                unique[str(path.resolve())] = path
            except OSError:
                unique[str(path)] = path
        return list(unique.values())

    def _stamp(self) -> tuple:
        info: list[tuple[str, float, int]] = []
        for path in self._files():
            try:
                stat = path.stat()
            except OSError:
                continue
            info.append((str(path), stat.st_mtime, stat.st_size))
        return tuple(info)


def _split_markdown(raw: str, *, doc: str) -> list[Chunk]:
    """按标题切块，块之间保留标题路径。"""
    lines = raw.splitlines()
    doc_title = ""
    stack: list[tuple[int, str]] = []
    current_heading = ""
    current_lines: list[str] = []
    chunks: list[Chunk] = []

    def flush() -> None:
        nonlocal current_lines
        body = "\n".join(current_lines).strip()
        if not body:
            current_lines = []
            return
        path = " / ".join(t for _, t in stack) or doc_title or doc
        for piece in _split_long(body):
            chunks.append(
                Chunk(
                    doc=doc,
                    title=doc_title or doc,
                    heading=current_heading,
                    path=path,
                    text=piece,
                )
            )
        current_lines = []

    for line in lines:
        match = _HEADING.match(line)
        if match:
            level = len(match.group(1))
            text = match.group(2).strip()
            flush()
            if level == 1 and not doc_title:
                doc_title = text
                stack = [(1, text)]
                current_heading = text
                continue
            # 弹出层级 >= 当前的所有标题
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, text))
            current_heading = text
            continue
        current_lines.append(line)

    flush()
    return chunks


def _split_long(text: str) -> list[str]:
    """超长段落按空行/句号切分，带少量重叠。"""
    if len(text) <= MAX_CHUNK_CHARS:
        return [text]

    pieces: list[str] = []
    buf = ""
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if buf and len(buf) + len(paragraph) + 2 > MAX_CHUNK_CHARS:
            pieces.append(buf.strip())
            buf = buf[-CHUNK_OVERLAP:] if len(buf) > CHUNK_OVERLAP else buf
        if len(paragraph) > MAX_CHUNK_CHARS:
            for i in range(0, len(paragraph), MAX_CHUNK_CHARS - CHUNK_OVERLAP):
                pieces.append(paragraph[i : i + MAX_CHUNK_CHARS])
            buf = ""
            continue
        buf = f"{buf}\n\n{paragraph}" if buf else paragraph
    if buf.strip():
        pieces.append(buf.strip())
    return pieces or [text]


# 单例：知识库是只读的，进程内复用一份索引
_default: KnowledgeBase | None = None


def default_knowledge(extra_dirs: Iterable[Path | str] | None = None) -> KnowledgeBase:
    global _default
    if _default is None or extra_dirs:
        _default = KnowledgeBase(extra_dirs)
    return _default
