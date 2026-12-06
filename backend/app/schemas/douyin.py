"""抖音CLI 请求模型：查询、投稿与评论互动。"""

from __future__ import annotations

from pydantic import Field

from .common import SchemaBase

__all__ = [
    "VideoListIn",
    "VideoTextIn",
    "FavoritesIn",
    "VideoUploadIn",
    "VideoPublishIn",
    "CommentListIn",
    "CommentWriteIn",
]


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


class VideoUploadIn(SchemaBase):
    """POST /api/v1/douyin/videos/upload：上传本地视频，换取投稿用媒体 ID。

    confirm=false 时只做本地预览（--dry-run），不会向抖音写入任何内容。
    """

    file: str = Field(min_length=1, description="本地视频绝对路径，通常来自素材库")
    confirm: bool = Field(default=False, description="用户已看过文件信息并确认上传")


class VideoPublishIn(SchemaBase):
    """POST /api/v1/douyin/videos/publish：上传并投稿发布。

    confirm=false 时只返回方案预览，不上传、不发布；confirm=true 才执行写操作。
    """

    file: str | None = Field(default=None, description="本地视频路径；与 video_id 二选一")
    video_id: str | None = Field(default=None, description="已上传得到的加密媒体 ID")
    title: str = Field(min_length=1, max_length=1000, description="最终标题，可含话题")
    cover_image: str | None = Field(default=None, description="本地封面图片路径，会先上传换取 image_id")
    cover_tsp: float | None = Field(default=None, ge=0, description="以视频第 N 秒画面作为封面")
    private_status: int = Field(default=0, ge=0, le=2, description="可见范围：0 全部、1 自己、2 好友")
    download_type: int | None = Field(default=None, ge=0, le=1, description="0 允许下载、1 不允许下载")
    confirm: bool = Field(default=False, description="用户已核对文件、标题、封面和可见范围")


class CommentListIn(SchemaBase):
    """POST /api/v1/douyin/comments/list：查询作品评论或某条评论的回复。"""

    video_id: str = Field(min_length=1)
    comment_id: str | None = Field(default=None, description="填写后查询该评论的二级回复")
    page_size: int = Field(default=20, ge=1, le=50)
    page_token: str = Field(default="0", description="非负数字游标")


class CommentWriteIn(SchemaBase):
    """POST /api/v1/douyin/comments/create|reply：发表评论或回复。

    confirm=false 时只做本地预览；confirm=true 才发送写请求。
    """

    video_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=1000)
    comment_id: str | None = Field(default=None, description="回复时填写被回复评论的 ID")
    confirm: bool = Field(default=False)
