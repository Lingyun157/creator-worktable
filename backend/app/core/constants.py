"""全局枚举与错误码定义。

所有取值严格对齐 docs/API.md 第二、三章，前后端共用同一套字典。
"""

from __future__ import annotations

from enum import StrEnum


# --------------------------------------------------------------------------
# 枚举字典
# --------------------------------------------------------------------------


class Platform(StrEnum):
    BILIBILI = "bilibili"
    DOUYIN = "douyin"
    LOCAL = "local"


PLATFORM_NAMES: dict[str, str] = {
    Platform.BILIBILI: "B站",
    Platform.DOUYIN: "抖音",
    Platform.LOCAL: "本地",
}


class MediaType(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"


MEDIA_TYPE_NAMES: dict[str, str] = {
    # 不写「无水印」：是否能拿到无水印版本取决于平台与水印来源，不是媒体类型属性
    MediaType.VIDEO: "视频",
    MediaType.AUDIO: "纯音频",
    MediaType.IMAGE: "高清封面图",
}

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".flv", ".wmv", ".webm", ".m4v", ".ts", ".mpg", ".mpeg", ".3gp"}
AUDIO_EXTS = {".mp3", ".wav", ".aac", ".m4a", ".flac", ".ogg", ".wma", ".opus", ".aiff"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tiff"}
SUPPORTED_EXTS = VIDEO_EXTS | AUDIO_EXTS | IMAGE_EXTS


def guess_media_type(ext: str) -> str | None:
    ext = ext.lower()
    if ext in VIDEO_EXTS:
        return MediaType.VIDEO
    if ext in AUDIO_EXTS:
        return MediaType.AUDIO
    if ext in IMAGE_EXTS:
        return MediaType.IMAGE
    return None


class QualityCode(StrEnum):
    ORIGINAL = "original"
    Q4K = "4k"
    Q1080P = "1080p"
    Q720P = "720p"
    Q480P = "480p"
    Q360P = "360p"
    AUDIO_ONLY = "audio_only"


QUALITY_RANK: dict[str, int] = {
    QualityCode.ORIGINAL: 100,
    QualityCode.Q4K: 90,
    QualityCode.Q1080P: 80,
    QualityCode.Q720P: 70,
    QualityCode.Q480P: 60,
    QualityCode.Q360P: 50,
    QualityCode.AUDIO_ONLY: 10,
}

QUALITY_NAMES: dict[str, str] = {
    QualityCode.ORIGINAL: "原画质",
    QualityCode.Q4K: "4K 超清",
    QualityCode.Q1080P: "1080P 高清",
    QualityCode.Q720P: "720P 高清",
    QualityCode.Q480P: "480P 清晰",
    QualityCode.Q360P: "360P 流畅",
    QualityCode.AUDIO_ONLY: "仅音频",
}


class ContentType(StrEnum):
    VIDEO = "video"
    PART = "part"
    COLLECTION = "collection"
    USER_POST = "user_post"


class TaskType(StrEnum):
    DOWNLOAD = "download"
    IMPORT = "import"
    CONVERT = "convert"
    TRIM = "trim"
    EXTRACT_AUDIO = "extract_audio"
    COMPRESS = "compress"
    SUBTITLE = "subtitle"
    CROP_COVER = "crop_cover"
    UPSCALE = "upscale"
    INTERPOLATE = "interpolate"
    ANIME_DENOISE = "anime_denoise"
    AGENT_VIDEO = "agent_video"
    AGENT_EDIT = "agent_edit"
    BACKUP = "backup"
    DEDUP_SCAN = "dedup_scan"


TASK_TYPE_NAMES: dict[str, str] = {
    TaskType.DOWNLOAD: "素材下载",
    TaskType.IMPORT: "素材导入",
    TaskType.CONVERT: "格式转换",
    TaskType.TRIM: "片段截取",
    TaskType.EXTRACT_AUDIO: "音视频分离",
    TaskType.COMPRESS: "画质压缩",
    TaskType.SUBTITLE: "字幕提取",
    TaskType.CROP_COVER: "封面裁剪",
    TaskType.UPSCALE: "视频超分",
    TaskType.INTERPOLATE: "视频补帧",
    TaskType.ANIME_DENOISE: "GPT 图去噪",
    TaskType.AGENT_VIDEO: "AI 智能成片",
    TaskType.AGENT_EDIT: "AI 自动剪辑",
    TaskType.BACKUP: "素材备份",
    TaskType.DEDUP_SCAN: "重复检测",
}


class EnhanceEngine(StrEnum):
    """画质增强执行引擎。"""

    AUTO = "auto"       # 有外部 AI 程序就用 AI，否则 ffmpeg
    FFMPEG = "ffmpeg"   # 仅用 ffmpeg（lanczos 放大 / minterpolate 补帧）
    AI = "ai"           # 强制外部 AI 程序，缺失时报 50001


class EnhanceModel(StrEnum):
    """内置可选模型档位（仅 AI 引擎使用，具体含义由外部程序解释）。"""

    FAST = "fast"
    BALANCED = "balanced"
    QUALITY = "quality"


class TaskStatus(StrEnum):
    PENDING = "pending"
    QUEUED = "queued"
    RUNNING = "running"
    PAUSED = "paused"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELED = "canceled"


TERMINAL_STATUSES = {TaskStatus.SUCCESS, TaskStatus.FAILED, TaskStatus.CANCELED}
ACTIVE_STATUSES = {TaskStatus.PENDING, TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.PAUSED}

# 状态机：当前状态 -> 允许迁移到的状态
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    TaskStatus.PENDING: {TaskStatus.QUEUED, TaskStatus.CANCELED},
    TaskStatus.QUEUED: {TaskStatus.RUNNING, TaskStatus.PAUSED, TaskStatus.CANCELED, TaskStatus.FAILED},
    TaskStatus.RUNNING: {TaskStatus.PAUSED, TaskStatus.CANCELED, TaskStatus.SUCCESS, TaskStatus.FAILED, TaskStatus.QUEUED},
    TaskStatus.PAUSED: {TaskStatus.QUEUED, TaskStatus.CANCELED},
    TaskStatus.SUCCESS: {TaskStatus.QUEUED},
    TaskStatus.FAILED: {TaskStatus.QUEUED},
    TaskStatus.CANCELED: {TaskStatus.QUEUED},
}


class MaterialStatus(StrEnum):
    READY = "ready"
    MISSING = "missing"
    CORRUPTED = "corrupted"


class DupStrategy(StrEnum):
    KEEP_LARGEST = "keep_largest"
    KEEP_EARLIEST = "keep_earliest"
    KEEP_HIGHEST_QUALITY = "keep_highest_quality"


class ImportMode(StrEnum):
    COPY = "copy"
    MOVE = "move"
    REFERENCE = "reference"


class BackupScope(StrEnum):
    ALL = "all"
    CATEGORIES = "categories"
    MATERIALS = "materials"


class BackupFormat(StrEnum):
    ZIP = "zip"
    COPY = "copy"


class EditorTarget(StrEnum):
    PREMIERE = "premiere"
    JIANYING = "jianying"


class BatchAction(StrEnum):
    ADD_TAGS = "add_tags"
    REMOVE_TAGS = "remove_tags"
    MOVE_CATEGORY = "move_category"
    DELETE = "delete"


class SubtitleFormat(StrEnum):
    SRT = "srt"
    VTT = "vtt"
    TXT = "txt"


class CropMode(StrEnum):
    COVER = "cover"
    CONTAIN = "contain"
    STRETCH = "stretch"


class CompressMode(StrEnum):
    CRF = "crf"
    TARGET_SIZE = "target_size"


class TrimMode(StrEnum):
    FAST = "fast"
    PRECISE = "precise"


class CleanupTarget(StrEnum):
    TEMP = "temp"
    CACHE = "cache"
    ORPHAN_DB = "orphan_db"
    MISSING_FILES = "missing_files"
    DUPLICATES = "duplicates"
    OLD_TASKS = "old_tasks"


class DedupScope(StrEnum):
    ALL = "all"
    CATEGORY = "category"
    IDS = "ids"


# --------------------------------------------------------------------------
# 内置分类
# --------------------------------------------------------------------------

DEFAULT_CATEGORIES: list[dict] = [
    {"slug": "all", "name": "全部素材", "color": "#4C8DFF", "icon": "files", "sort_order": 0, "virtual": True},
    {"slug": "bilibili-video", "name": "B站视频", "color": "#FB7299", "icon": "video-camera", "sort_order": 20},
    {"slug": "douyin-video", "name": "抖音视频", "color": "#00F2EA", "icon": "video-camera", "sort_order": 30},
    {"slug": "audio", "name": "音频素材", "color": "#9C6ADE", "icon": "headset", "sort_order": 40},
    {"slug": "cover", "name": "封面素材", "color": "#FF9800", "icon": "picture", "sort_order": 50},
    {"slug": "personal", "name": "自用素材", "color": "#4CAF50", "icon": "folder", "sort_order": 60},
    {"slug": "output", "name": "工具产出", "color": "#607D8B", "icon": "magic-stick", "sort_order": 70},
]


# --------------------------------------------------------------------------
# 错误码
# --------------------------------------------------------------------------


class ErrorCode:
    OK = 0

    # 10xxx 通用
    VALIDATION_ERROR = 10001
    NOT_FOUND = 10002
    CONFLICT = 10003
    UNSUPPORTED_MEDIA = 10004

    # 20xxx 解析
    INVALID_URL = 20001
    UNSUPPORTED_PLATFORM = 20002
    PARSE_FAILED = 20003
    PARSE_NOT_FOUND = 20004
    PARSE_FORBIDDEN = 20005
    PARSE_TIMEOUT = 20006

    # 30xxx 下载与任务
    DOWNLOAD_FAILED = 30001
    DISK_FULL = 30002
    TASK_CANCELED = 30003
    INVALID_TASK_STATE = 30004
    QUEUE_FULL = 30005

    # 40xxx 素材库
    MATERIAL_NOT_FOUND = 40001
    FILE_MISSING = 40002
    CATEGORY_NOT_FOUND = 40003
    TAG_CONFLICT = 40004
    INVALID_PATH = 40005

    # 50xxx 工具集
    TOOL_UNAVAILABLE = 50001
    MEDIA_PROCESS_FAILED = 50002
    INVALID_TIME_RANGE = 50003

    # 60xxx 备份
    BACKUP_FAILED = 60001

    # 70xxx 系统
    PATH_NOT_WRITABLE = 70001
    UPDATE_CHECK_FAILED = 70002

    # 90xxx 内部
    INTERNAL_ERROR = 90001


ERROR_MESSAGES: dict[int, str] = {
    ErrorCode.OK: "ok",
    ErrorCode.VALIDATION_ERROR: "参数校验失败",
    ErrorCode.NOT_FOUND: "请求的资源不存在",
    ErrorCode.CONFLICT: "资源已存在，操作冲突",
    ErrorCode.UNSUPPORTED_MEDIA: "不支持的文件类型",
    ErrorCode.INVALID_URL: "链接格式不正确，请检查后重试",
    ErrorCode.UNSUPPORTED_PLATFORM: "暂不支持该平台，当前仅支持 B站 与 抖音",
    ErrorCode.PARSE_FAILED: "解析失败：平台返回内容异常",
    ErrorCode.PARSE_NOT_FOUND: "作品不存在或已被删除",
    ErrorCode.PARSE_FORBIDDEN: "该内容需要登录或存在访问权限限制",
    ErrorCode.PARSE_TIMEOUT: "解析超时，请稍后重试",
    ErrorCode.DOWNLOAD_FAILED: "下载失败",
    ErrorCode.DISK_FULL: "磁盘空间不足，请清理后重试",
    ErrorCode.TASK_CANCELED: "任务已取消",
    ErrorCode.INVALID_TASK_STATE: "当前任务状态不支持该操作",
    ErrorCode.QUEUE_FULL: "队列已满，请等待现有任务完成",
    ErrorCode.MATERIAL_NOT_FOUND: "素材不存在或已被删除",
    ErrorCode.FILE_MISSING: "素材文件已丢失",
    ErrorCode.CATEGORY_NOT_FOUND: "分类不存在",
    ErrorCode.TAG_CONFLICT: "标签已存在",
    ErrorCode.INVALID_PATH: "路径不存在或不可读",
    ErrorCode.TOOL_UNAVAILABLE: "该工具不可用：缺少必要依赖",
    ErrorCode.MEDIA_PROCESS_FAILED: "媒体处理失败",
    ErrorCode.INVALID_TIME_RANGE: "截取区间无效",
    ErrorCode.BACKUP_FAILED: "备份失败",
    ErrorCode.PATH_NOT_WRITABLE: "路径不可写",
    ErrorCode.UPDATE_CHECK_FAILED: "版本检查失败",
    ErrorCode.INTERNAL_ERROR: "服务内部错误，请查看日志",
}

# 业务码 -> HTTP 状态码
ERROR_HTTP_STATUS: dict[int, int] = {
    ErrorCode.VALIDATION_ERROR: 422,
    ErrorCode.UNSUPPORTED_MEDIA: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.PARSE_NOT_FOUND: 404,
    ErrorCode.MATERIAL_NOT_FOUND: 404,
    ErrorCode.CATEGORY_NOT_FOUND: 404,
    ErrorCode.FILE_MISSING: 404,
    ErrorCode.CONFLICT: 409,
    ErrorCode.TAG_CONFLICT: 409,
    ErrorCode.INVALID_TASK_STATE: 409,
    ErrorCode.TOOL_UNAVAILABLE: 409,
    ErrorCode.PARSE_FORBIDDEN: 403,
    ErrorCode.INVALID_URL: 400,
    ErrorCode.UNSUPPORTED_PLATFORM: 400,
    ErrorCode.PARSE_FAILED: 400,
    ErrorCode.PARSE_TIMEOUT: 400,
    ErrorCode.QUEUE_FULL: 400,
    ErrorCode.INVALID_PATH: 400,
    ErrorCode.INVALID_TIME_RANGE: 400,
    ErrorCode.DOWNLOAD_FAILED: 500,
    ErrorCode.DISK_FULL: 500,
    ErrorCode.TASK_CANCELED: 500,
    ErrorCode.MEDIA_PROCESS_FAILED: 500,
    ErrorCode.BACKUP_FAILED: 500,
    ErrorCode.PATH_NOT_WRITABLE: 500,
    ErrorCode.UPDATE_CHECK_FAILED: 500,
    ErrorCode.INTERNAL_ERROR: 500,
}


def http_status_for(code: int) -> int:
    return ERROR_HTTP_STATUS.get(code, 400 if code < 90000 else 500)


# --------------------------------------------------------------------------
# 其他常量
# --------------------------------------------------------------------------

TASK_ID_PREFIX = "tsk_"
QUEUE_MAX_SIZE = 200
BATCH_PARSE_MAX = 50
BATCH_DOWNLOAD_MAX = 100
BATCH_MATERIAL_MAX = 500
# ---------------- 解析耗时预算 ----------------
# 与 frontend/src/api/parse.ts 的请求超时对齐：前端 30s / 批量 120s，
# 后端必须在这之前给出明确结论，否则 axios 先超时、后端线程还在跑，
# 用户反复重试就会把线程池和 yt-dlp 子进程堆满（「有时候超时」的根因）。
PARSE_TOTAL_BUDGET = 20       # 单条解析整条链路总预算（秒）
PARSE_CHANNEL_BUDGET = 12     # 单个解析通道最多占用的预算（秒）
PARSE_BATCH_BUDGET = 100      # 批量解析整体预算（秒）
PARSE_MIN_CHANNEL_BUDGET = 2  # 剩余预算低于此值不再尝试新通道

PARSE_CACHE_TTL = 300         # 秒，真实解析结果缓存
PARSE_MOCK_CACHE_TTL = 15     # 秒，降级结果短缓存：避免一次失败让假数据驻留 5 分钟
PARSE_SHORT_CACHE_TTL = 3600  # 秒，短链 → 长链映射缓存
PARSE_TOKEN_TTL = 600         # 秒，解析凭证有效期

ILLEGAL_FILENAME_CHARS = '\\/:*?"<>|\r\n\t'
MAX_FILENAME_LENGTH = 200

DEFAULT_NAMING_TEMPLATE = "{title}-{author}-{quality}"
