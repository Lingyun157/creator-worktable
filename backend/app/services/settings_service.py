"""设置项服务：默认值字典 + 读写 + 校验。

键名与默认值严格对齐 docs/API.md 附录「设置项字典」。
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import config
from app.core.errors import AppError, validation_error
from app.core.utils import validate_target_dir
from app.db.models import Setting

logger = logging.getLogger(__name__)


def _download_dir_default() -> str:
    return str(config.download_path)


def _backup_dir_default() -> str:
    return str(config.backup_path)


def _temp_dir_default() -> str:
    return str(config.temp_path)


SETTING_DEFAULTS: dict[str, Any] = {
    "storage.download_dir": _download_dir_default(),
    "storage.organize_by_platform": True,
    "storage.category_subdir": True,
    "storage.temp_dir": _temp_dir_default(),
    "download.default_quality": "original",
    "download.default_media_type": "video",
    "download.max_concurrent": 3,
    "download.retry_times": 2,
    "download.retry_delay": 3,
    "download.timeout": 30,
    "download.naming_template": "{title}-{author}-{quality}",
    "download.auto_add_to_library": True,
    "download.remove_watermark": True,
    "download.user_agent": None,
    "download.cookie_bilibili": None,
    "download.cookie_douyin": None,
    "library.default_category_id": None,
    "library.auto_scan_on_start": False,
    "tools.ffmpeg_path": None,
    "tools.yt_dlp_path": None,
    "tools.output_dir": None,
    "tools.hardware_accel": False,
    "tools.subtitle_model": "base",
    # 画质增强（超分 / 补帧）：留空表示用内置 ffmpeg 通道
    "tools.upscale_bin": None,
    "tools.upscale_args": "-i {input} -o {output} -s {scale} -n {model}",
    "tools.interpolate_bin": None,
    "tools.interpolate_args": "-i {input} -o {output} -m {model}",
    "tools.enhance_model": "balanced",
    # GPT 二次元图去噪：默认使用 D:/gpt洗图 的独立 venv 与模型，不复制重依赖
    "tools.anime_denoise_home": "D:/gpt洗图",
    "tools.anime_denoise_python": None,
    #: 抖音开放 CLI 可执行文件；默认指向官方安装器部署在 D 盘的版本
    "tools.douyin_cli_path": "D:/douyin-open-cli/bin/douyin-open-cli.exe",
    #: 本地 Whisper 模型目录（CTranslate2 格式）。配置后字幕提取完全离线，
    #: 不再尝试联网下载模型；留空则使用缓存目录或按需下载。
    "tools.subtitle_model_dir": None,
    #: HuggingFace 端点（模型下载源）。默认国内镜像，留空使用官方源。
    #: 注意：改动后需重启服务才生效（huggingface_hub 在导入时读取该环境变量）。
    "tools.hf_endpoint": "https://hf-mirror.com",

    # ---------------- AI 智能成片（Agent） ----------------
    # 全能模型：负责剧本创作、分镜拆分（默认走 Anthropic 原生协议）
    "agent.llm_provider": "anthropic",
    "agent.llm_base_url": None,
    "agent.llm_api_key": None,
    "agent.llm_model": "claude-opus-4-1",
    "agent.llm_max_tokens": 4096,
    "agent.llm_temperature": 0.7,
    # 图片模型：负责把分镜描述画成图（OpenAI Images 兼容协议）
    "agent.image_provider": "openai",
    "agent.image_base_url": None,
    "agent.image_api_key": None,
    "agent.image_model": "gpt-image-1",
    "agent.image_size": "1536x1024",
    #: 图片密钥留空时是否复用全能模型的密钥（很多中转站是同一把）
    "agent.image_reuse_llm_key": True,
    # 渲染环境：留空则自动从 PATH 查找
    "agent.node_path": None,
    "agent.npm_path": None,
    "agent.remotion_dir": None,
    #: 是否允许助手执行写操作（下载、跑工具、提交成片）。关闭后只保留查询类工具。
    "agent.allow_write_tools": True,
    #: 额外的知识库目录（多个用英文分号分隔），会和工作台内置说明书一起被检索
    "agent.knowledge_dirs": None,
    #: 安装 Remotion 渲染依赖时使用的 npm 源。默认走国内镜像，
    #: 首次成片需要拉取 200+ 个包，官方源在国内往往极慢甚至超时。
    #: 留空表示跟随用户全局 npm 配置。
    "agent.npm_registry": "https://registry.npmmirror.com",

    "backup.default_target": _backup_dir_default(),
    "backup.format": "zip",
    "system.theme": "light",
    #: 界面皮肤预设：aemeath=爱弥斯主题、native=原生简洁、custom=用户 DIY。
    #: 视觉由前端运行时切换，这里只负责跨浏览器/重装后的持久化。
    "system.skin": "aemeath",
    "system.language": "zh-CN",
    "system.auto_check_update": True,
    "system.update_url": "https://example.com/worktable/latest.json",
    "system.keep_task_days": 30,
    "compliance.disclaimer_accepted": False,
    "compliance.disclaimer_version": None,
}

# 路径类设置项（写入前做可写性校验，不存在则创建）
PATH_KEYS = {"storage.download_dir", "storage.temp_dir", "backup.default_target", "tools.output_dir"}

# 必须**已存在**的路径（不自动创建）：外部程序与本地模型目录
EXISTING_PATH_KEYS = {
    "tools.ffmpeg_path",
    "tools.yt_dlp_path",
    "tools.upscale_bin",
    "tools.interpolate_bin",
    "tools.anime_denoise_home",
    "tools.anime_denoise_python",
    "tools.douyin_cli_path",
    "tools.subtitle_model_dir",
    "agent.node_path",
    "agent.npm_path",
}

# 数值范围约束：(最小值, 最大值)
RANGE_KEYS: dict[str, tuple[float, float]] = {
    "download.max_concurrent": (1, 10),
    "download.retry_times": (0, 5),
    "download.retry_delay": (0, 120),
    "download.timeout": (5, 600),
    "system.keep_task_days": (1, 3650),
    "agent.llm_max_tokens": (512, 32000),
    "agent.llm_temperature": (0, 2),
}

ENUM_KEYS: dict[str, set[str]] = {
    "download.default_quality": {"original", "4k", "1080p", "720p", "480p", "360p", "audio_only"},
    "download.default_media_type": {"video", "audio", "image"},
    "backup.format": {"zip", "copy"},
    "system.theme": {"light", "dark", "auto"},
    "system.skin": {"aemeath", "native", "custom"},
    "agent.llm_provider": {"anthropic", "openai", "deepseek", "moonshot", "dashscope", "zhipu", "custom"},
    "agent.image_provider": {"openai", "dashscope", "siliconflow", "custom"},
}


def dump_value(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def load_value(raw: str | None) -> Any:
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


class SettingsService:
    """以请求级 Session 为作用域的设置读写。"""

    def __init__(self, db: Session) -> None:
        self.db = db
        self._cache: dict[str, Any] | None = None

    # ---------- 读 ----------

    def _load(self) -> dict[str, Any]:
        if self._cache is not None:
            return self._cache
        rows = self.db.scalars(select(Setting)).all()
        values = dict(SETTING_DEFAULTS)
        customized: list[str] = []
        for row in rows:
            if row.key in values:
                values[row.key] = load_value(row.value)
                customized.append(row.key)
        values["_meta"] = {
            "updated_at": (
                max((r.updated_at for r in rows), default=None).strftime("%Y-%m-%dT%H:%M:%S")
                if rows
                else None
            ),
            "customized": sorted(customized),
        }
        self._cache = values
        return values

    def all(self) -> dict[str, Any]:
        return dict(self._load())

    def get(self, key: str, default: Any = None) -> Any:
        return self._load().get(key, default)

    # ---------- 派生值 ----------

    def download_dir(self) -> Path:
        raw = self.get("storage.download_dir") or _download_dir_default()
        return Path(raw)

    def temp_dir(self) -> Path:
        raw = self.get("storage.temp_dir") or _temp_dir_default()
        return Path(raw)

    def tools_output_dir(self) -> Path:
        raw = self.get("tools.output_dir")
        if raw:
            return Path(raw)
        return self.download_dir() / "工具产出"

    def backup_dir(self) -> Path:
        raw = self.get("backup.default_target") or _backup_dir_default()
        return Path(raw)

    def naming_template(self) -> str:
        return self.get("download.naming_template") or "{title}-{author}-{quality}"

    def max_concurrent(self) -> int:
        return int(self.get("download.max_concurrent", config.max_concurrent))

    def retry_times(self) -> int:
        return int(self.get("download.retry_times", 2))

    def retry_delay(self) -> int:
        return int(self.get("download.retry_delay", 3))

    def request_timeout(self) -> int:
        return int(self.get("download.timeout", 30))

    def ffmpeg_path(self) -> str | None:
        return self.get("tools.ffmpeg_path") or config.resolve_ffmpeg()

    def ytdlp_path(self) -> str | None:
        return self.get("tools.yt_dlp_path") or config.resolve_ytdlp()

    # ---------- 写 ----------

    def update(self, payload: dict[str, Any]) -> dict[str, Any]:
        unknown = [k for k in payload if k not in SETTING_DEFAULTS]
        if unknown:
            raise validation_error(f"未知的设置项：{', '.join(unknown)}")

        for key, value in payload.items():
            if value is None:
                # null 表示恢复默认值
                self._write(key, SETTING_DEFAULTS[key])
                continue
            self._validate(key, value)
            self._write(key, value)
        self._cache = None
        return self.all()

    def reset(self, keys: list[str] | None = None) -> dict[str, Any]:
        targets = keys or list(SETTING_DEFAULTS.keys())
        unknown = [k for k in targets if k not in SETTING_DEFAULTS]
        if unknown:
            raise validation_error(f"未知的设置项：{', '.join(unknown)}")
        for key in targets:
            self._write(key, SETTING_DEFAULTS[key])
        self._cache = None
        return self.all()

    def _write(self, key: str, value: Any) -> None:
        row = self.db.get(Setting, key)
        if row is None:
            row = Setting(key=key, value=dump_value(value))
            self.db.add(row)
        else:
            row.value = dump_value(value)
            row.updated_at = datetime.now()
        self.db.flush()

    def _validate(self, key: str, value: Any) -> None:
        if key in RANGE_KEYS:
            low, high = RANGE_KEYS[key]
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                raise validation_error(f"{key} 必须是数字")
            if not (low <= value <= high):
                raise validation_error(f"{key} 必须在 {int(low)}~{int(high)} 之间")
        if key in ENUM_KEYS and value not in ENUM_KEYS[key]:
            allowed = "、".join(sorted(ENUM_KEYS[key]))
            raise validation_error(f"{key} 取值无效，可选：{allowed}")
        if key in EXISTING_PATH_KEYS and value:
            # 外部程序 / 本地模型目录：只校验存在性，不自动创建（避免误建空目录掩盖配置错误）
            if not Path(value).exists():
                raise AppError(70001, f"路径不存在：{value}")
        elif key in PATH_KEYS and value:
            validate_target_dir(str(value), create=True)


def get_settings_service(db: Session) -> SettingsService:
    return SettingsService(db)
