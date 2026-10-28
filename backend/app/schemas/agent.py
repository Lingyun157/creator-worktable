"""AI 智能成片（Agent）请求 / 响应模型。

对应 API：
- 15.1 GET  /agent/capabilities  能力与环境探测
- 15.2 POST /agent/generate      提交自然语言创作任务
- 15.3 GET  /agent/runs/{id}     查看某次创作的剧本、分镜与产物
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from app.schemas.common import SchemaBase


class AgentGenerateIn(SchemaBase):
    """自然语言创作请求。

    `prompt` 是一句话需求即可，模型负责扩写成剧本与分镜；
    `duration` 是成片目标时长（秒），会换算成镜头数量与每镜时长。
    """

    prompt: str = Field(min_length=2, max_length=2000, description="自然语言创作需求")
    duration: float = Field(default=30, ge=5, le=300, description="成片目标时长（秒）")
    aspect: Literal["16:9", "9:16", "1:1", "4:3"] = Field(
        default="16:9", description="画幅：横屏 / 竖屏 / 方形"
    )
    style: str | None = Field(default=None, max_length=200, description="风格倾向，可留空")
    with_images: bool = Field(default=True, description="是否为分镜生成配图（关闭则纯文字排版）")
    add_to_library: bool = Field(default=True, description="成片是否入库到素材库")
    title: str | None = Field(default=None, max_length=100, description="自定义标题，留空则由模型生成")


class AgentEditIn(SchemaBase):
    """素材自动剪辑请求（15.7）。

    和 `/generate` 的分工：那个是「无中生有」——模型写剧本、生成配图；
    这个是「你来拍，我来剪」——素材是用户自己的，模型只做剪辑决策。

    素材必须在素材库里（先导入），这里只传 id，不传文件：
    剪辑要读真实时长/分辨率，路径自己拼容易出错，也让鉴权少一条口子。
    """

    material_ids: list[int] = Field(
        min_length=1,
        max_length=30,
        description="参与剪辑的素材 ID，顺序即建议的上片顺序",
    )
    copy_text: str = Field(
        default="",
        max_length=8000,
        description="文案；每行一段，行数即段落数。留空则只做画面剪辑、不配字幕",
    )
    request: str = Field(
        default="",
        max_length=500,
        description="剪辑手法要求，如「快节奏卡点、每段 3 秒、叠化转场、保留现场声」",
    )
    target_duration: float | None = Field(
        default=None,
        ge=3,
        le=900,
        description="成片目标时长（秒）；留空则按素材与文案自然决定",
    )
    aspect: Literal["16:9", "9:16", "1:1", "4:3"] | None = Field(
        default=None,
        description="成片画幅；留空则跟随第一个素材",
    )
    keep_audio: bool = Field(default=False, description="是否保留素材现场原声（默认静音，靠字幕叙事）")
    add_to_library: bool = Field(default=True, description="成片是否入库到素材库")
    title: str | None = Field(default=None, max_length=100, description="自定义标题，留空则由模型生成")


class AgentCapabilitiesOut(SchemaBase):
    """能力探测出参：模型配置 + 渲染环境。"""

    llm: dict[str, Any]
    image: dict[str, Any]
    render: dict[str, Any]
    aspects: list[str]
    ready: bool


class AgentChatMessageIn(SchemaBase):
    """对话历史里的一条消息。只允许 user / assistant，工具轨迹由后端自己维护。"""

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AgentChatIn(SchemaBase):
    """对话式助手请求（15.4）。

    有状态的部分（工具轨迹、检索片段）不回传，前端只需要带最近的对话文本；
    真正的操作结果都以工具返回为准，不依赖历史。
    """

    message: str = Field(min_length=1, max_length=4000, description="用户这句话")
    history: list[AgentChatMessageIn] = Field(default_factory=list, max_length=20)
    allow_write: bool | None = Field(
        default=None,
        description="是否允许执行写操作；留空则跟随设置 agent.allow_write_tools",
    )


class AgentRunOut(SchemaBase):
    """一次创作的中间产物（用于前端展示剧本 / 分镜 / 配图）。"""

    task_id: str
    prompt: str = ""
    duration: float = 0
    aspect: str = "16:9"
    script: dict[str, Any] | None = None
    storyboard: dict[str, Any] | None = None
    plan: dict[str, Any] | None = None
    images: list[dict[str, Any]] = Field(default_factory=list)
    video_path: str | None = None
    video_url: str | None = None
