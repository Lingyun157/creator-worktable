"""Mock 解析器：yt-dlp 缺失或平台接口不可用时的降级实现。

产出结构化示例数据并标记 is_mock=True，用于：
1. 开发环境无外网 / 未安装 yt-dlp 时联调全链路；
2. 前端 UI 在「模拟模式」下的可演示性。

注意：绝不伪造真实下载内容，实际写盘时由下载服务生成说明文件。
"""

from __future__ import annotations

import hashlib
from datetime import datetime

from app.core.constants import ContentType, MediaType, Platform, QualityCode
from app.services.parsers.base import BaseParser, ParseItem, ParseQuality, ParseResult

_MOCK_TITLES = [
    "【4K】城市夜景延时摄影合集",
    "3分钟看懂量子纠缠｜硬核科普",
    "古风转场素材包｜无水印",
    "雨天窗边氛围感空镜",
    "赛博朋克风格城市漫步",
    "治愈系风景素材｜雪山云海",
]

_MOCK_AUTHORS = ["创作小王", "影像研究所", "空镜素材铺", "剪辑师阿May", "素材搬运工"]


def _pick(seq: list[str], seed: str) -> str:
    idx = int(hashlib.md5(seed.encode("utf-8")).hexdigest(), 16) % len(seq)
    return seq[idx]


class MockParser(BaseParser):
    """生成稳定可复现的模拟解析结果（同一 URL 结果一致）。"""

    def __init__(self, platform: str, real_parser: BaseParser | None = None, reason: str = "") -> None:
        self.platform = platform
        self.real_parser = real_parser
        self.reason = reason

    def match(self, url: str) -> bool:
        return bool(self.real_parser and self.real_parser.match(url))

    def extract_id(self, url: str) -> str:
        return self.real_parser.extract_id(url) if self.real_parser else ""

    def parse(self, url: str, *, expand_collection: bool = True) -> ParseResult:
        content_id = self.extract_id(url) or hashlib.md5(url.encode()).hexdigest()[:12]
        seed = f"{self.platform}:{content_id}"
        title = _pick(_MOCK_TITLES, seed)
        author = _pick(_MOCK_AUTHORS, seed)

        # 合集判定：链接里带 space/collection/合集特征时展开
        is_collection = bool(
            expand_collection
            and ("collectiondetail" in url or "space.bilibili.com" in url or "/collection/" in url)
        )
        item_count = 3 if is_collection else 1

        items: list[ParseItem] = []
        for i in range(item_count):
            item_title = f"{title}｜P{i + 1}" if is_collection else title
            items.append(
                ParseItem(
                    item_id=f"{content_id}-{i + 1}" if is_collection else content_id,
                    index=i + 1,
                    title=item_title,
                    url=url if not is_collection else f"{url}?p={i + 1}",
                    duration=120.0 + i * 37.5,
                    cover_url=f"https://picsum.photos/seed/{content_id}{i}/1280/720",
                    qualities=[
                        ParseQuality(code=QualityCode.Q4K, label="4K 超清", format="mp4", bitrate=8_000_000, size=183_500_000),
                        ParseQuality(code=QualityCode.Q1080P, label="1080P 高清", format="mp4", bitrate=3_000_000, size=69_000_000),
                        ParseQuality(code=QualityCode.Q720P, label="720P 高清", format="mp4", bitrate=1_500_000, size=34_000_000),
                        ParseQuality(code=QualityCode.Q480P, label="480P 清晰", format="mp4", bitrate=800_000, size=18_000_000),
                    ],
                    available_media_types=[MediaType.VIDEO, MediaType.AUDIO, MediaType.IMAGE],
                    watermark_free=True,
                )
            )

        return ParseResult(
            platform=self.platform,
            url=url,
            content_id=content_id,
            content_type=ContentType.COLLECTION if is_collection else ContentType.VIDEO,
            title=title,
            author_name=author,
            author_id=hashlib.md5(author.encode()).hexdigest()[:8],
            author_avatar=f"https://picsum.photos/seed/{author}/100/100",
            cover_url=items[0].cover_url,
            duration=items[0].duration,
            description=f"（模拟模式数据，解析时间 {datetime.now():%Y-%m-%d %H:%M}）{self.reason}",
            is_collection=is_collection,
            items=items,
            is_mock=True,
            parse_source="mock",
        )
