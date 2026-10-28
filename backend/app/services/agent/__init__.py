"""AI 视频 Agent：自然语言 → 剧本 → 分镜 → 配图 → 自动剪辑成片。

管线与业界「Claude + Remotion」方案一致：大模型自己不产视频，它产出结构化
分镜与视觉参数，由 Remotion 用代码逐帧渲染，最后 FFmpeg 合成 MP4。

模块划分
--------
- `settings`  读写 agent.* 配置（模型、密钥、渲染引擎路径）
- `llm`       全能模型客户端（Anthropic 原生 / OpenAI 兼容双通道）
- `image_gen` 图片模型客户端（OpenAI Images 兼容）
- `prompts`   剧本、分镜两段结构化提示词
- `pipeline`  编排：剧本 → 分镜 → 并行配图 → props.json
- `remotion`  Remotion 工程生成、依赖安装、渲染
- `service`   任务提交与能力探测（供 API 层调用）
"""

from app.services.agent.service import AgentService

__all__ = ["AgentService"]
