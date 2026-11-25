"""创作工具模型（docs/API.md 第十三章）。

- 13.1 GET  /tools                 -> ToolListOut / ToolInfoOut
- 13.2 POST /tools/convert         -> ConvertIn
- 13.3 POST /tools/trim            -> TrimIn
- 13.4 POST /tools/extract-audio   -> ExtractAudioIn
- 13.5 POST /tools/compress        -> CompressIn
- 13.6 POST /tools/duration        -> DurationIn / DurationOut / DurationItemOut
- 13.7 POST /tools/subtitle        -> SubtitleIn
- 13.8 POST /tools/crop-cover      -> CropCoverIn
- 13.9 GET  /tools/tasks/{id}/output-> ToolOutputOut
- 13.10 POST /tools/upscale        -> UpscaleIn（视频超分辨率）
- 13.11 POST /tools/interpolate    -> InterpolateIn（视频补帧）
- 13.12 POST /tools/anime-denoise  -> AnimeDenoiseIn（GPT 二次元图去噪）
- 各提交类接口统一响应 -> ToolSubmitOut
"""

from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from .common import SchemaBase

__all__ = [
    "ToolInfoOut",
    "ToolListOut",
    "ConvertIn",
    "TrimIn",
    "ExtractAudioIn",
    "CompressIn",
    "DurationIn",
    "DurationItemOut",
    "DurationOut",
    "SubtitleIn",
    "CropCoverIn",
    "UpscaleIn",
    "InterpolateIn",
    "AnimeDenoiseIn",
    "ToolSubmitOut",
    "ToolOutputOut",
]


class ToolInfoOut(SchemaBase):
    """工具卡片（13.1 `tools` 元素）。"""

    key: str
    name: str
    description: str = ""
    icon: str = ""
    group: str = "media"
    available: bool = False
    requires: list[str] = Field(default_factory=list)
    missing_deps: list[str] = Field(default_factory=list)
    endpoint: str = ""


class ToolListOut(SchemaBase):
    """13.1 GET /api/v1/tools 响应 data。"""

    ffmpeg_available: bool = False
    tools: list[ToolInfoOut] = Field(default_factory=list)


class ConvertIn(SchemaBase):
    """13.2 POST /api/v1/tools/convert 请求体（1~50 条素材）。"""

    material_ids: list[int] = Field(min_length=1, max_length=50)
    container: str = Field(min_length=1, description="mp4 / mkv / mov / mp3 / wav / m4a / gif")
    video_codec: str = "copy"
    audio_codec: str = "aac"
    crf: int = Field(default=23, ge=0, le=51)
    preset: str = "medium"
    resolution: str | None = None
    audio_bitrate: str = "192k"
    output_dir: str | None = None
    add_to_library: bool = True


class TrimIn(SchemaBase):
    """13.3 POST /api/v1/tools/trim 请求体。

    `end <= start` 由路由/服务抛 50003（INVALID_TIME_RANGE），此处不做 422 短路。
    """

    material_id: int
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    mode: str = "fast"
    output_format: str | None = None
    reencode: bool = False
    output_dir: str | None = None
    add_to_library: bool = True


class ExtractAudioIn(SchemaBase):
    """13.4 POST /api/v1/tools/extract-audio 请求体（1~50 条视频）。"""

    material_ids: list[int] = Field(min_length=1, max_length=50)
    format: str = "mp3"
    bitrate: str = "192k"
    sample_rate: int = 44100
    channels: int = 2
    output_dir: str | None = None
    add_to_library: bool = True


class CompressIn(SchemaBase):
    """13.5 POST /api/v1/tools/compress 请求体（1~20 条素材）。"""

    material_ids: list[int] = Field(min_length=1, max_length=20)
    mode: str = "crf"
    crf: int = Field(default=26, ge=0, le=51)
    target_size_mb: float | None = Field(default=None, gt=0)
    resolution: str | None = None
    preset: str = "slow"
    max_bitrate: str | None = None
    output_dir: str | None = None
    add_to_library: bool = True

    @model_validator(mode="after")
    def _check_target_size(self) -> "CompressIn":
        if self.mode == "target_size" and self.target_size_mb is None:
            raise ValueError("mode=target_size 时必须提供 target_size_mb")
        return self


class DurationIn(SchemaBase):
    """13.6 POST /api/v1/tools/duration 请求体（同步接口，建议 ≤200 条）。"""

    material_ids: list[int] = Field(min_length=1, max_length=200)
    refresh: bool = False


class DurationItemOut(SchemaBase):
    """13.6 items 元素。"""

    material_id: int
    title: str = ""
    duration: float | None = None
    size: int = 0
    resolution: str | None = None
    media_type: str = "video"
    ok: bool = True
    error: str | None = None


class DurationOut(SchemaBase):
    """13.6 响应 data。"""

    total_duration: float = 0.0
    total_size: int = 0
    items: list[DurationItemOut] = Field(default_factory=list)


class SubtitleIn(SchemaBase):
    """13.7 POST /api/v1/tools/subtitle 请求体。"""

    material_id: int
    language: str = "zh"
    model: str = "base"
    format: str = "srt"
    translate_to: str | None = None
    output_dir: str | None = None


class CropCoverIn(SchemaBase):
    """13.8 POST /api/v1/tools/crop-cover 请求体（视频素材与本地图片二选一）。"""

    material_id: int | None = None
    image_path: str | None = None
    ratio: str = "16:9"
    width: int | None = Field(default=None, gt=0)
    height: int | None = Field(default=None, gt=0)
    mode: str = "cover"
    anchor: str = "center"
    timestamp: float = Field(default=0.0, ge=0)
    format: str = "jpg"
    output_dir: str | None = None
    add_to_library: bool = True

    @model_validator(mode="after")
    def _require_source(self) -> "CropCoverIn":
        if self.material_id is None and not (self.image_path and self.image_path.strip()):
            raise ValueError("material_id 与 image_path 至少需要一个")
        return self


class ToolSubmitOut(SchemaBase):
    """工具类提交接口的统一响应 data（13.2~13.5、13.7、13.8、13.10、13.11）。"""

    task_ids: list[str] = Field(default_factory=list)
    total: int = 0
    queue_position: int = 0
    expected_duration: float | None = None
    model: str | None = None
    estimated_seconds: int | None = None
    engine: str | None = None


class UpscaleIn(SchemaBase):
    """13.10 POST /api/v1/tools/upscale 请求体：视频超分辨率。

    - `target_resolution` 优先于 `scale`（如 `1080p` / `4k`）
    - `engine=auto` 时若已配置外部 AI 程序则用 AI，否则用 ffmpeg lanczos 放大
    """

    material_ids: list[int] = Field(min_length=1, max_length=20)
    scale: float = Field(default=2.0, ge=1.0, le=4.0, description="放大倍数，1~4")
    target_resolution: str | None = Field(default=None, description="目标分辨率预设：720p/1080p/2k/4k")
    engine: Literal["auto", "ffmpeg", "ai"] = "auto"
    model: str | None = Field(default=None, description="AI 模型档位：fast/balanced/quality")
    sharpen: bool = Field(default=True, description="放大后锐化，减轻插值发虚")
    crf: int = Field(default=18, ge=0, le=51)
    preset: str = "medium"
    output_dir: str | None = None
    add_to_library: bool = True


class InterpolateIn(SchemaBase):
    """13.11 POST /api/v1/tools/interpolate 请求体：视频补帧。

    `mode=multiplier` 按原帧率倍数补帧；`mode=target_fps` 直接指定目标帧率。
    """

    material_ids: list[int] = Field(min_length=1, max_length=20)
    mode: Literal["multiplier", "target_fps"] = "multiplier"
    multiplier: float = Field(default=2.0, ge=1.0, le=8.0)
    target_fps: float | None = Field(default=None, gt=0, le=480)
    engine: Literal["auto", "ffmpeg", "ai"] = "auto"
    model: str | None = Field(default=None, description="AI 模型档位：fast/balanced/quality")
    mi_mode: Literal["mci", "blend", "dup"] = Field(default="mci", description="mci=运动补偿，blend=混合，dup=复制帧")
    mc_mode: Literal["obmc", "aobmc"] = Field(
        default="obmc",
        description="运动估计块模式：obmc 更快（默认），aobmc 更准但耗时约翻倍",
    )
    me_mode: Literal["bidir", "bilat"] = Field(
        default="bilat",
        description="运动估计方向：bilat 更快（默认），bidir 更准但更慢",
    )
    vsbmc: bool = Field(default=False, description="可变块运动补偿，更准但明显更慢")
    search_param: int = Field(default=16, ge=4, le=64, description="运动估计搜索精度，越小越快")
    crf: int = Field(default=18, ge=0, le=51)
    preset: str = "veryfast"
    parallel: int | None = Field(
        default=None, ge=1, le=8,
        description="并行段数（null=按 CPU 核数与分辨率自动决定；1=单进程）",
    )
    output_dir: str | None = None
    add_to_library: bool = True

    @model_validator(mode="after")
    def _check_fps(self) -> "InterpolateIn":
        if self.mode == "target_fps" and not self.target_fps:
            raise ValueError("mode=target_fps 时必须提供 target_fps")
        return self


class AnimeDenoiseIn(SchemaBase):
    """13.12 POST /tools/anime-denoise 请求体：GPT 二次元图去噪。

    `method=all` 生成 7 种候选及原尺寸对比图，登记为一张对比素材。
    `l0` 只作用于带 ``_l0`` 的方法：纹理残留调大，腮红/淡阴影被抹平调小。
    """

    material_ids: list[int] = Field(min_length=1, max_length=20)
    method: Literal[
        "esrgan60_l0", "esrgan60", "cugan60_l0", "cugan60", "apisr",
        "l0_0.001", "l0_0.0005", "all",
    ] = Field(default="esrgan60_l0", description="去噪方案；all=7 种候选 + 对比图")
    l0: float = Field(default=0.001, ge=0, le=0.05)
    device: Literal["auto", "cuda", "cpu", "mps"] = "auto"
    output_dir: str | None = None
    add_to_library: bool = True


class ToolOutputOut(SchemaBase):
    """13.9 GET /api/v1/tools/tasks/{task_id}/output 响应 data。"""

    task_id: str
    output_paths: list[str] = Field(default_factory=list)
    material_ids: list[int] = Field(default_factory=list)
    file_size: int = 0
