"""抖音CLI 查询请求模型。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = ["VideoListIn", "VideoTextIn", "FavoritesIn"]


class VideoListIn(SchemaBase):
    """POST /api/v1/douyin/videos/list：查询自己的作品。"""

    count: int = Field(default=20, ge=1, le=30)
    min_time: int = Field(default=0, ge=0, description="投稿发布时间下界，Unix 毫秒")
    max_time: int = Field(default=0, ge=0, description="投稿发布时间上界，Unix 毫秒；0=当前")


class VideoTextIn(SchemaBase):
    """POST /api/v1/douyin/videos/text：按作品 ID 提取口播文案。

    抖音作品 ID 是 19 位整数，前端 JS 的 Number 无法精确表示，
    因此接口按字符串接收，再由后端转换后传给 CLI。
    """

    video_id: str = Field(min_length=1)


class FavoritesIn(SchemaBase):
    """POST /api/v1/douyin/favorites：查询收藏作品，时间单位为微秒。"""

    count: int = Field(default=20, ge=1, le=30)
    min_time: int = Field(default=0, ge=0, description="收藏时间下界，Unix 微秒")
    max_time: int = Field(default=0, ge=0, description="收藏时间上界，Unix 微秒；0=当前")
