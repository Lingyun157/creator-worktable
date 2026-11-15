"""基于 yt-dlp 的通用平台解析器实现。"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.constants import ContentType, ErrorCode, MediaType, Platform, QualityCode
from app.core.errors import AppError
from app.services.parsers import ytdlp
from app.services.parsers.base import (
    BaseParser,
    ParseItem,
    ParseQuality,
    ParseResult,
    format_qualities_from_formats,
)

logger = logging.getLogger(__name__)


def _merge_cookies(base: str | None, extra: dict[str, str]) -> str:
    """把额外 cookie 合并到基础 cookie 字符串中，已存在的不覆盖。"""
    pairs: dict[str, str] = {}
    if base:
        for pair in base.replace("；", ";").split(";"):
            pair = pair.strip()
            if "=" in pair:
                k, v = pair.split("=", 1)
                pairs[k.strip()] = v.strip()
    for k, v in extra.items():
        if k not in pairs:
            pairs[k] = v
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def _fetch_douyin_base_cookies(timeout: int = 5) -> dict[str, str]:
    """访问抖音首页获取 __ac_nonce 等基础 cookie（不含 JS 生成的 s_v_web_id）。"""
    try:
        with httpx.Client(
            follow_redirects=True,
            timeout=timeout,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0.0.0 Safari/537.36"
                ),
            },
        ) as client:
            client.get("https://www.douyin.com/")
            return dict(client.cookies)
    except Exception as exc:  # noqa: BLE001
        logger.debug("获取抖音基础 cookie 失败：%s", exc)
        return {}


class YtDlpParser(BaseParser):
    """把 yt-dlp 的 info dict 映射为统一的 ParseResult。"""

    def __init__(self, platform: str, *, cookies_setting: str | None = None, timeout: int = 30) -> None:
        self.platform = platform
        self.cookies_setting = cookies_setting
        self.timeout = timeout

    # ---------- 主入口 ----------

    def parse(self, url: str, *, expand_collection: bool = True) -> ParseResult:
        self._ensure_supported(url)
        cookies = self.cookies_setting
        # 抖音需要 __ac_nonce 等基础 cookie，自动补充；这一步也纳入预算，
        # 否则固定 10s 会叠加在 yt-dlp 子进程之前把总耗时推过头
        if self.platform == Platform.DOUYIN:
            cookie_timeout = max(1, min(5, self.timeout // 2))
            cookies = _merge_cookies(cookies, _fetch_douyin_base_cookies(cookie_timeout))
        try:
            info = ytdlp.run_json(
                url,
                timeout=self.timeout,
                playlist_limit=50 if expand_collection else 1,
                cookies=cookies,
            )
        except ytdlp.YtDlpUnavailable as exc:
            raise ParserUnavailable(str(exc)) from exc

        if info.get("_type") == "playlist" or info.get("entries"):
            return self._from_playlist(url, info, expand_collection)
        return self._from_single(url, info)

    # ---------- 映射 ----------

    def _from_single(self, url: str, info: dict[str, Any], *, index: int = 1, as_part: bool = False) -> ParseResult:
        item = self._build_item(info, url, index=index)
        return ParseResult(
            platform=self.platform,
            url=url,
            content_id=str(info.get("id") or self.extract_id(url)),
            content_type=ContentType.PART if as_part else self._detect_content_type(url),
            title=info.get("title") or "未命名素材",
            author_name=info.get("uploader") or info.get("channel") or "",
            author_id=str(info.get("uploader_id") or ""),
            author_avatar=info.get("uploader_thumbnail") or "",
            cover_url=info.get("thumbnail"),
            duration=info.get("duration"),
            description=(info.get("description") or "")[:2000],
            is_collection=False,
            items=[item],
            is_mock=False,
        )

    def _from_playlist(self, url: str, info: dict[str, Any], expand_collection: bool) -> ParseResult:
        raw_entries = info.get("entries") or []
        entries = [e for e in raw_entries if e][: 50 if expand_collection else 20]
        items: list[ParseItem] = []
        for i, entry in enumerate(entries, start=1):
            entry_url = entry.get("webpage_url") or entry.get("url") or f"{url}?p={i}"
            items.append(self._build_item(entry, entry_url, index=i, fallback_title=f"第 {i} 集"))
        if not items:
            raise AppError(ErrorCode.PARSE_NOT_FOUND, "合集内容为空或不可访问")

        first = items[0]
        return ParseResult(
            platform=self.platform,
            url=url,
            content_id=str(info.get("id") or self.extract_id(url)),
            content_type=ContentType.COLLECTION,
            title=info.get("title") or "未命名合集",
            author_name=info.get("uploader") or info.get("channel") or "",
            author_id=str(info.get("uploader_id") or ""),
            author_avatar=info.get("uploader_thumbnail") or "",
            cover_url=info.get("thumbnail") or first.cover_url,
            duration=sum(i.duration or 0 for i in items) or None,
            description=(info.get("description") or "")[:2000],
            is_collection=True,
            items=items,
            is_mock=False,
        )

    def _build_item(
        self,
        info: dict[str, Any],
        url: str,
        *,
        index: int = 1,
        fallback_title: str = "",
    ) -> ParseItem:
        formats = info.get("formats") or []
        qualities = format_qualities_from_formats(formats, is_audio=False)
        # 原画质档位始终置顶，便于前端默认选中
        qualities.insert(
            0,
            ParseQuality(
                code=QualityCode.ORIGINAL,
                label="原画质",
                format=info.get("ext") or "mp4",
                bitrate=None,
                size=info.get("filesize") or info.get("filesize_approx"),
            ),
        )
        media_types = [MediaType.VIDEO, MediaType.AUDIO]
        if info.get("thumbnail"):
            media_types.append(MediaType.IMAGE)

        return ParseItem(
            item_id=str(info.get("id") or self.extract_id(url) or index),
            index=index,
            title=info.get("title") or fallback_title or "未命名素材",
            url=url,
            duration=info.get("duration"),
            cover_url=info.get("thumbnail"),
            qualities=qualities,
            available_media_types=media_types,
            watermark_free=True,
        )


class ParserUnavailable(RuntimeError):
    """真实解析不可用（yt-dlp 缺失或调用失败），交由注册表降级到 Mock。"""
