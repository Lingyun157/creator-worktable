"""Agent 配置读取与 provider 推导。

所有可调项都存在 settings 表（`agent.*` 前缀），本模块只负责把它们
归一化成客户端需要的 base_url / api_key / model 三元组。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import config
from app.core.errors import AppError, tool_unavailable
from app.core.constants import ErrorCode
from app.core.paths import resolve_external
from app.services.settings_service import SettingsService


# provider -> (协议, 默认 base_url, 默认模型)
# 协议只有两种：anthropic（/v1/messages）与 openai（/chat/completions）。
LLM_PRESETS: dict[str, tuple[str, str, str]] = {
    "anthropic": ("anthropic", "https://api.anthropic.com/v1", "claude-opus-4-1"),
    "openai": ("openai", "https://api.openai.com/v1", "gpt-4.1"),
    "deepseek": ("openai", "https://api.deepseek.com/v1", "deepseek-chat"),
    "moonshot": ("openai", "https://api.moonshot.cn/v1", "kimi-k2-0905-preview"),
    "dashscope": ("openai", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-max"),
    "zhipu": ("openai", "https://open.bigmodel.cn/api/paas/v4", "glm-4.6"),
    "custom": ("openai", "", ""),
}

# 图片模型 provider -> (默认 base_url, 默认模型, 单图尺寸)
IMAGE_PRESETS: dict[str, tuple[str, str, str]] = {
    "openai": ("https://api.openai.com/v1", "gpt-image-1", "1536x1024"),
    "dashscope": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "wanx2.1-t2i-turbo", "1280*720"),
    "siliconflow": ("https://api.siliconflow.cn/v1", "Kwai-Kolors/Kolors", "1024x576"),
    "custom": ("", "", "1024x1024"),
}


@dataclass(slots=True)
class LLMConfig:
    provider: str
    protocol: str      # anthropic | openai
    base_url: str
    api_key: str
    model: str
    max_tokens: int
    temperature: float


@dataclass(slots=True)
class ImageConfig:
    provider: str
    base_url: str
    api_key: str
    model: str
    size: str


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class AgentSettings:
    """把 settings 表里的 agent.* 读成强类型对象。"""

    def __init__(self, settings: SettingsService) -> None:
        self.settings = settings

    # ---------- 全能模型 ----------

    def llm(self) -> LLMConfig:
        provider = str(self.settings.get("agent.llm_provider") or "anthropic").strip().lower()
        if provider not in LLM_PRESETS:
            provider = "custom"
        protocol, default_base, default_model = LLM_PRESETS[provider]

        base_url = str(self.settings.get("agent.llm_base_url") or "").strip() or default_base
        model = str(self.settings.get("agent.llm_model") or "").strip() or default_model
        api_key = str(self.settings.get("agent.llm_api_key") or "").strip()

        if not base_url:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "未配置 AI 模型地址：请在「设置 → AI 创作」中填写 Base URL",
            )
        if not model:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "未配置 AI 模型名称：请在「设置 → AI 创作」中填写模型 ID",
            )
        if not api_key:
            raise tool_unavailable(["大模型 API Key"])

        return LLMConfig(
            provider=provider,
            protocol=protocol,
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            model=model,
            max_tokens=int(self.settings.get("agent.llm_max_tokens") or 4096),
            temperature=float(self.settings.get("agent.llm_temperature") or 0.7),
        )

    # ---------- 图片模型 ----------

    def image(self) -> ImageConfig:
        provider = str(self.settings.get("agent.image_provider") or "openai").strip().lower()
        if provider not in IMAGE_PRESETS:
            provider = "custom"
        default_base, default_model, default_size = IMAGE_PRESETS[provider]

        base_url = str(self.settings.get("agent.image_base_url") or "").strip() or default_base
        model = str(self.settings.get("agent.image_model") or "").strip() or default_model
        api_key = str(self.settings.get("agent.image_api_key") or "").strip()
        # 没单独填图片密钥时，允许复用大模型密钥（很多中转站是同一把）
        if not api_key and _as_bool(self.settings.get("agent.image_reuse_llm_key")):
            api_key = str(self.settings.get("agent.llm_api_key") or "").strip()

        if not base_url or not model:
            raise AppError(
                ErrorCode.VALIDATION_ERROR,
                "未配置图片模型：请在「设置 → AI 创作」中填写图片模型地址与模型 ID",
            )
        if not api_key:
            raise tool_unavailable(["图片模型 API Key"])

        return ImageConfig(
            provider=provider,
            base_url=base_url.rstrip("/"),
            api_key=api_key,
            model=model,
            size=str(self.settings.get("agent.image_size") or default_size),
        )

    # ---------- 渲染引擎 ----------

    def node_path(self) -> str | None:
        """返回可用的 node 可执行文件路径。

        优先使用随程序分发的便携版（``bin/node.exe``），其次才查系统 PATH，
        这样即使目标机器没装 Node 也能渲染成片。
        """
        override = str(self.settings.get("agent.node_path") or "").strip()
        if override and Path(override).exists():
            return override
        return resolve_external("node")

    def npm_path(self) -> str | None:
        override = str(self.settings.get("agent.npm_path") or "").strip()
        if override and Path(override).exists():
            return override
        # Windows 上 npm 是 npm.cmd，resolve_external 已按平台补充扩展名
        return resolve_external("npm") or resolve_external("npx")

    def npm_registry(self) -> str | None:
        """安装渲染依赖时使用的 npm 源；留空表示跟随全局 npm 配置。"""
        value = str(self.settings.get("agent.npm_registry") or "").strip()
        return value or None

    def remotion_dir(self) -> Path:
        """Remotion 工程目录，默认放在数据目录下，可被用户覆盖。"""
        override = str(self.settings.get("agent.remotion_dir") or "").strip()
        if override:
            return Path(override).expanduser()
        return config.data_path / "agent" / "remotion"

    def work_root(self) -> Path:
        """每次任务的产物根目录。"""
        return config.data_path / "agent" / "runs"
