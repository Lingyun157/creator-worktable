"""解析器抽象层：统一数据结构 + 平台解析器基类。

设计要点（PRD 3.1 + 第八章风险 1）：
- 平台规则变动只影响单个 parser 子类，注册表与上层服务无需改动；
- 真实解析按「原生平台 API → yt-dlp」的优先级尝试，全部失败才降级为
  `MockParser`，返回 is_mock=True 的结构化数据，保证接口链路可联调。
"""

from __future__ import annotations

import abc
import re
from dataclasses import asdict, dataclass, field
from typing import Any

import httpx

from app.core.constants import ContentType, ErrorCode, MediaType, Platform, QualityCode
from app.core.errors import AppError, validation_error

# --------------------------------------------------------------------------
# 数据结构
# --------------------------------------------------------------------------


@dataclass
class ParseQuality:
    code: str
    label: str
    format: str = "mp4"
    bitrate: int | None = None
    size: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParseItem:
    item_id: str
    index: int
    title: str
    url: str
    duration: float | None = None
    cover_url: str | None = None
    qualities: list[ParseQuality] = field(default_factory=list)
    available_media_types: list[str] = field(default_factory=lambda: [MediaType.VIDEO, MediaType.AUDIO, MediaType.IMAGE])
    watermark_free: bool = True
    #: 供下载阶段复用的平台内部标识（如 B站 的 bvid / cid / aid），
    #: 使下载时无需重新解析即可直连取流。
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["qualities"] = [q.to_dict() for q in self.qualities]
        return d


@dataclass
class ParseResult:
    platform: str
    url: str
    content_id: str
    content_type: str
    title: str
    author_name: str = ""
    author_id: str = ""
    author_avatar: str = ""
    cover_url: str | None = None
    duration: float | None = None
    description: str = ""
    is_collection: bool = False
    items: list[ParseItem] = field(default_factory=list)
    expires_in: int = 600
    is_mock: bool = False
    #: 产出该结果的解析通道：`bilibili-api` / `yt-dlp` / `mock`
    parse_source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform,
            "url": self.url,
            "content_id": self.content_id,
            "content_type": self.content_type,
            "title": self.title,
            "author": {
                "id": self.author_id,
                "name": self.author_name,
                "avatar_url": self.author_avatar,
            },
            "cover_url": self.cover_url,
            "duration": self.duration,
            "description": self.description,
            "is_collection": self.is_collection,
            "items": [i.to_dict() for i in self.items],
            "expires_in": self.expires_in,
            "is_mock": self.is_mock,
            "parse_source": self.parse_source or ("mock" if self.is_mock else "yt-dlp"),
        }

    @property
    def qualities(self) -> list[ParseQuality]:
        return self.items[0].qualities if self.items else []


# --------------------------------------------------------------------------
# URL 工具
# --------------------------------------------------------------------------

_URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


def extract_url(text: str) -> str:
    """从分享文案中提取链接（抖音分享文案常带大段文字）。"""
    text = (text or "").strip()
    if not text:
        raise validation_error("链接不能为空")
    m = _URL_RE.search(text)
    return m.group(0).rstrip("，。,.;;)）】]") if m else text


def normalize_url(url: str) -> str:
    return url.strip().replace("&amp;", "&")


def resolve_short_url(url: str, timeout: int = 5) -> str:
    """展开 b23.tv / v.douyin.com 短链，失败时返回原链接。

    只发一次 GET 并用 stream 拿最终 URL（不下载响应体），避免原来的
    HEAD 失败再 GET 双请求把耗时叠到 20s。映射结果由 ParseService 缓存，
    因此同一个短链只会付一次网络代价。
    """
    short_hosts = ("b23.tv", "v.douyin.com", "v.kuaishou.com", "xhslink.com")
    if not any(h in url for h in short_hosts):
        return url
    try:
        with httpx.Client(
            follow_redirects=True, timeout=httpx.Timeout(timeout, connect=2.0)
        ) as client:
            with client.stream("GET", url) as resp:
                return str(resp.url)
    except Exception:  # noqa: BLE001 - 短链展开失败不阻断主流程
        return url


def format_qualities_from_formats(formats: list[dict[str, Any]], is_audio: bool = False) -> list[ParseQuality]:
    """把 yt-dlp 的 formats 列表压缩成画质档位列表（从高到低）。"""
    if is_audio:
        return [
            ParseQuality(code=QualityCode.AUDIO_ONLY, label="仅音频", format="mp3", bitrate=192000)
        ]

    best: dict[str, dict[str, Any]] = {}
    for f in formats:
        height = f.get("height")
        if not height:
            continue
        if f.get("vcodec") in (None, "none"):
            continue
        if height >= 2160:
            code = QualityCode.Q4K
        elif height >= 1080:
            code = QualityCode.Q1080P
        elif height >= 720:
            code = QualityCode.Q720P
        elif height >= 480:
            code = QualityCode.Q480P
        else:
            code = QualityCode.Q360P
        cur = best.get(code)
        if cur is None or (f.get("tbr") or 0) > (cur.get("tbr") or 0):
            best[code] = f

    order = [QualityCode.Q4K, QualityCode.Q1080P, QualityCode.Q720P, QualityCode.Q480P, QualityCode.Q360P]
    labels = {
        QualityCode.Q4K: "4K 超清",
        QualityCode.Q1080P: "1080P 高清",
        QualityCode.Q720P: "720P 高清",
        QualityCode.Q480P: "480P 清晰",
        QualityCode.Q360P: "360P 流畅",
    }
    out: list[ParseQuality] = []
    for code in order:
        f = best.get(code)
        if not f:
            continue
        out.append(
            ParseQuality(
                code=code,
                label=labels[code],
                format=(f.get("ext") or "mp4"),
                bitrate=int(f["tbr"] * 1000) if f.get("tbr") else None,
                size=f.get("filesize") or f.get("filesize_approx"),
            )
        )
    if not out:
        out = [ParseQuality(code=QualityCode.ORIGINAL, label="原画质", format="mp4")]
    return out


# --------------------------------------------------------------------------
# 基类
# --------------------------------------------------------------------------


class BaseParser(abc.ABC):
    """平台解析器基类。"""

    platform: str = ""
    #: 命中该平台 URL 的正则
    url_patterns: tuple[str, ...] = ()
    #: 用于从 URL 中提取内容 ID 的正则列表
    id_patterns: tuple[str, ...] = ()

    def match(self, url: str) -> bool:
        return any(re.search(p, url, re.IGNORECASE) for p in self.url_patterns)

    def extract_id(self, url: str) -> str:
        for p in self.id_patterns:
            m = re.search(p, url, re.IGNORECASE)
            if m:
                return m.group(1)
        return ""

    @abc.abstractmethod
    def parse(self, url: str, *, expand_collection: bool = True) -> ParseResult:
        ...

    # ---------- 辅助 ----------

    def _detect_content_type(self, url: str, is_collection: bool = False) -> str:
        if is_collection:
            return ContentType.COLLECTION
        if re.search(r"[?&]p=\d+", url):
            return ContentType.PART
        return ContentType.VIDEO

    def _ensure_supported(self, url: str) -> None:
        if not url.lower().startswith(("http://", "https://")):
            raise AppError(ErrorCode.INVALID_URL, "链接必须以 http:// 或 https:// 开头")
        if not self.match(url):
            raise AppError(ErrorCode.UNSUPPORTED_PLATFORM)
