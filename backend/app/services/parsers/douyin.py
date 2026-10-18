"""抖音解析器：单个作品 / 短链 / 主页作品列表。"""

from __future__ import annotations

import re

from app.core.constants import ContentType, Platform
from app.services.parsers.ytdlp_parser import YtDlpParser


class DouyinParser(YtDlpParser):
    platform = Platform.DOUYIN
    url_patterns = (
        r"douyin\.com",
        r"iesdouyin\.com",
    )
    id_patterns = (
        r"/video/(\d{6,})",
        r"modal_id=(\d{6,})",
        r"/note/(\d{6,})",
        r"v\.douyin\.com/([0-9A-Za-z_-]+)",
    )

    def __init__(self, *, cookies: str | None = None, timeout: int = 30) -> None:
        super().__init__(Platform.DOUYIN, cookies_setting=cookies, timeout=timeout)

    def _detect_content_type(self, url: str, is_collection: bool = False) -> str:
        if re.search(r"douyin\.com/user/", url):
            return ContentType.USER_POST
        return super()._detect_content_type(url, is_collection)
