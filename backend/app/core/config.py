"""应用配置与路径管理。

只承载「程序运行必需」的配置（路径、端口、Broker 等）；
面向用户的可调项全部存放在数据库 settings 表，见 services/settings_service.py。
"""

from __future__ import annotations

import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent.parent
PROJECT_DIR = BACKEND_DIR.parent


def _default_documents_dir() -> Path:
    """用户文档目录，取不到时退回用户主目录。"""
    home = Path.home()
    docs = home / "Documents"
    if docs.is_dir():
        return docs
    return home


class AppConfig(BaseSettings):
    """进程级配置，来源优先级：环境变量 > .env > 默认值。"""

    model_config = SettingsConfigDict(
        env_prefix="WORKTABLE_",
        env_file=str(BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    version: str = "1.0.0"
    app_name: str = "创作者多功能工作台"

    host: str = "127.0.0.1"
    port: int = 8000
    debug: bool = False

    data_dir: str = ""
    default_download_dir: str = ""

    task_broker: str = "auto"  # auto | celery | inline
    redis_url: str = "redis://127.0.0.1:6379/0"
    max_concurrent: int = 3

    ffmpeg_path: str = ""
    ytdlp_path: str = ""

    force_real_parse: bool = False
    #: 强制模拟模式：不下发真实网络请求，解析与下载均返回结构化模拟结果。
    #: 用于自动化测试与离线演示。
    mock_mode: bool = False

    # ---------- 模型下载（字幕提取等） ----------
    #: HuggingFace 端点。默认走国内镜像；置空表示使用官方源。
    #: 必须在 huggingface_hub 被导入**之前**写入环境变量才会生效。
    hf_endpoint: str = "https://hf-mirror.com"
    #: 单个模型文件下载超时（秒），避免模型源不通时长时间挂起
    hf_download_timeout: int = 60
    #: 是否允许按需下载模型。测试环境置 false，可让「模型未就绪」快速返回 50001，
    #: 而不是发起一次可能长达数十分钟的下载。
    allow_model_download: bool = True

    # ---------- 派生路径 ----------

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir) if self.data_dir else BACKEND_DIR / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def temp_path(self) -> Path:
        p = self.data_path / "temp"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def cache_path(self) -> Path:
        p = self.data_path / "cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def thumbnail_path(self) -> Path:
        p = self.cache_path / "thumbnails"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def log_path(self) -> Path:
        p = self.data_path / "logs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.data_path / "worktable.db"

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    @property
    def download_path(self) -> Path:
        raw = self.default_download_dir
        p = Path(raw) if raw else _default_documents_dir() / "创作工作台素材"
        return p

    @property
    def backup_path(self) -> Path:
        return _default_documents_dir() / "创作工作台备份"

    @property
    def frontend_dist(self) -> Path:
        return PROJECT_DIR / "frontend" / "dist"

    # ---------- 外部依赖探测 ----------

    def resolve_ffmpeg(self) -> str | None:
        if self.ffmpeg_path and Path(self.ffmpeg_path).exists():
            return self.ffmpeg_path
        found = shutil.which("ffmpeg")
        if found:
            return found
        # Windows 常见安装位置兜底
        if sys.platform == "win32":
            for cand in (
                r"C:\ffmpeg\bin\ffmpeg.exe",
                r"C:\Program Files\ffmpeg\bin\ffmpeg.exe",
            ):
                if Path(cand).exists():
                    return cand
        return None

    def resolve_ffprobe(self) -> str | None:
        ffmpeg = self.resolve_ffmpeg()
        if ffmpeg:
            probe = Path(ffmpeg).with_name("ffprobe" + (".exe" if os.name == "nt" else ""))
            if probe.exists():
                return str(probe)
        return shutil.which("ffprobe")

    def resolve_ytdlp(self) -> str | None:
        if self.mock_mode:
            return None
        if self.ytdlp_path and Path(self.ytdlp_path).exists():
            return self.ytdlp_path
        found = shutil.which("yt-dlp")
        if found:
            return found
        return None

    # ---------- HuggingFace 环境 ----------

    def apply_hf_environment(self) -> None:
        """写入 HuggingFace 相关环境变量。

        **必须早于 `huggingface_hub` 的导入**：该库在导入时就把 `HF_ENDPOINT`
        读进模块常量，之后再设置环境变量不会生效——这正是「国内镜像已配置、
        请求却仍打向不可达的 huggingface.co 并长时间重试」的根因。
        """
        if self.hf_endpoint:
            os.environ["HF_ENDPOINT"] = self.hf_endpoint
        os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", str(self.hf_download_timeout))
        os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "10")


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    return AppConfig()


config = get_config()
# 尽早生效：任何导入 app.core.config 的模块都会先完成镜像配置
config.apply_hf_environment()
