"""B站解析器：单视频 / 分P / 合集 / UP主作品。"""

from __future__ import annotations

import re

from app.core.constants import Platform
from app.services.parsers.ytdlp_parser import YtDlpParser


class BilibiliParser(YtDlpParser):
    platform = Platform.BILIBILI
    url_patterns = (
        r"bilibili\.com",
        r"b23\.tv",
        r"acg\.tv",
        r"bilibili\.tv",
    )
    id_patterns = (
        r"(BV[0-9A-Za-z]{10})",
        r"/video/av(\d+)",
        r"[?&]bvid=(BV[0-9A-Za-z]{10})",
        r"b23\.tv/([0-9A-Za-z]+)",
    )

    def __init__(self, *, cookies: str | None = None, timeout: int = 30) -> None:
        super().__init__(Platform.BILIBILI, cookies_setting=cookies, timeout=timeout)

    def _detect_content_type(self, url: str, is_collection: bool = False) -> str:
        if re.search(r"space\.bilibili\.com", url):
            from app.core.constants import ContentType

            return ContentType.USER_POST
        if re.search(r"/(list|medialist|collectiondetail)/", url):
            from app.core.constants import ContentType

            return ContentType.COLLECTION
        return super()._detect_content_type(url, is_collection)
