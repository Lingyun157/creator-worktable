# AI 能力：成片、助手与 MCP

工作台的 AI 部分有三层，从「固定流水线」到「开放操作」再到「对外暴露」：

```
① 成片流水线   一句话 → 剧本 → 分镜 → 配图 → Remotion 渲染 → MP4
② 对话助手     自然语言 → 模型选工具 → 真实调用 Service → 结果回填
③ MCP 服务器   把同一套工具暴露给 Claude Desktop / Cursor 等外部客户端
```

三者共用同一份**工具注册表**（`backend/app/services/agent/tools.py`）和**知识库**
（`backend/app/services/agent/knowledge/`），不存在三套实现。

---

## 一、成片流水线

`POST /api/v1/agent/generate` → 异步任务 `agent_video` → `data/agent/runs/<task_id>/`

| 阶段 | 进度 | 产出 |
|---|---|---|
| 剧本 | 5~18 | `script.json`：标题、一句话梗概、分场旁白与画面描述 |
| 分镜 | 18~30 | `storyboard.json`：每镜时长、字幕、运镜、转场、配图提示词、配色 |
| 配图 | 30~70 | `images/scene_XX.png`，3 路并发，失败镜头留空 |
| 渲染 | 70~99 | `output.mp4`，Remotion 逐帧渲染后 FFmpeg 编码 |

**稳定性设计**：不让模型生成 TSX 代码，只产出结构化分镜。运镜/转场是闭合枚举，
模型给出组件不认识的值（`slowZoomIn`、`dissolve`、9 秒镜头）会在
`_normalize_storyboard` 里就地纠正——创意交给模型，可执行性交给代码。

---

## 二、对话助手

`POST /api/v1/agent/chat`

```json
{
  "message": "把素材库里最新的视频补帧到 60fps",
  "history": [{"role": "user", "content": "..."}],
  "allow_write": null
}
```

响应：

```json
{
  "reply": "已提交补帧任务 tsk_xxx，均衡档预计 10 分钟左右。",
  "tool_calls": [
    {"step": 1, "name": "search_materials", "arguments": {"page_size": 1}, "ok": true, "elapsed_ms": 18, "summary": "total=42"},
    {"step": 2, "name": "run_tool", "arguments": {"tool": "interpolate", "material_ids": [7]}, "ok": true, "elapsed_ms": 62, "summary": "task_ids=[...]"}
  ],
  "knowledge": [{"doc": "30-tools.md", "path": "创作工具 / 补帧 interpolate / 补帧的耗时预期", "score": 1.0}],
  "allow_write": true,
  "steps": 2
}
```

### 执行循环

```
检索知识 → 组装系统提示 → 模型回合
    ├─ 有 tool_calls → 逐个执行（异常转成可读错误）→ 结果回填 → 下一回合
    └─ 无 tool_calls → 返回文本
最多 6 轮；用尽后强制收口，要求模型基于已有结果作答
```

- 单条工具结果截断到 6000 字，避免一次列表把上下文撑爆
- 工具异常不会中断对话，会作为 `{"error": ...}` 回填给模型，由它解释给用户
- 历史只接受 `user` / `assistant`，且强制以 `user` 开头（Anthropic 协议要求）

### 权限边界

`agent.allow_write_tools`（设置 → AI 创作）控制写权限：

- 开启：15 个工具全可用
- 关闭：只剩 8 个查询类工具，**写工具的 schema 根本不下发**，模型无从调用

即使硬调也会被 `ToolContext.require_write` 拦下。删除素材、删除记录、清空数据
**没有对应工具**，只能用户手动操作——这是刻意的。

---

## 三、工具清单

| 域 | 工具 | 类型 | 作用 |
|---|---|---|---|
| 知识 | `search_knowledge` | 读 | 检索工作台说明书 |
| 知识 | `check_environment` | 读 | ffmpeg / 模型 / Node 状态 |
| 素材 | `library_stats` | 读 | 总量、分类、平台、体积、时长 |
| 素材 | `search_materials` | 读 | 关键词/平台/类型/标签/时长检索 |
| 素材 | `get_material` | 读 | 单条详情 + 文件是否存在 |
| 素材 | `import_local_files` | 写 | 导入本地文件/目录 |
| 下载 | `parse_link` | 读 | 只解析不下载 |
| 下载 | `create_download` | 写 | 建 B站/抖音下载任务 |
| 下载 | `list_downloads` | 读 | 历史记录与失败原因 |
| 任务 | `list_tasks` | 读 | 任务列表 + 状态汇总 |
| 任务 | `get_task` | 读 | 进度、参数、错误、产物 |
| 任务 | `control_task` | 写 | 暂停/继续/取消/重试 |
| 工具 | `run_tool` | 写 | 转码/截取/压缩/提音频/提字幕/裁封面/超分/补帧 |
| 工具 | `get_tool_output` | 读 | 产出路径与入库素材 ID |
| 成片 | `create_ai_video` | 写 | 提交成片任务 |

新增工具只需在 `tools.py` 里加一个 `@tool(...)` 函数，三端（内置助手、
OpenAI 协议、Anthropic 协议、MCP）自动同步。

---

## 四、知识库（RAG）

`backend/app/services/agent/knowledge/` 下 6 篇 Markdown，约 43 个片段：

| 文档 | 内容 |
|---|---|
| `00-overview.md` | 模块地图、任务状态机、数据存放位置 |
| `10-download.md` | 支持链接、画质码、Cookie、合集、失败排查 |
| `20-library.md` | 检索参数、分类、标签、查重、丢失、删除 |
| `30-tools.md` | 8 个工具的全部参数与耗时预期 |
| `40-agent-video.md` | 成片参数、产物、模型配置、常见失败 |
| `50-settings-faq.md` | 设置项说明 + 7 个高频问题 |

### 检索实现

不引入向量库，用「中文二元组 + BM25」：

- 分块：按 `##` / `###` 标题切，块内保留标题路径（`创作工具 / 补帧 / 耗时预期`）
- 分词：CJK 单字 + 二元组，英文/数字按词；标题命中额外加权 25%
- 排序：BM25（k1=1.5, b=0.75），分数归一化到 0~1
- 缓存：按文件 mtime 失效，进程内复用索引

选它的理由：说明书只有几万字，向量模型下载动辄几百 MB、还得吃显存；
BM25 零依赖、毫秒级、结果可解释（能看到命中哪一段）。中文短查询实测
「补帧要多久」「B站只有480P」「视频转mp3」都能准确命中对应章节。

### 注入策略

每轮对话同时给模型两样东西：

1. **当前问题的 top-4 原文片段**（精确，省 token）
2. **全量目录**（让模型知道还有什么没查到，可以主动调 `search_knowledge`）

额外知识库：设置里 `agent.knowledge_dirs` 可指向自己的 `.md` 目录
（多个用 `;` 分隔），会内置说明一起被检索。

---

## 五、MCP 服务器

`backend/mcp_server.py` 是标准的 stdio MCP 服务器，零第三方依赖。

```bash
python backend/mcp_server.py                 # 作为 MCP 服务运行
python backend/mcp_server.py --print-config  # 打印客户端配置
python backend/mcp_server.py --selftest      # 列出工具/文档并试检索
```

### 客户端配置

`claude_desktop_config.json`（Claude Desktop）或 Cursor 的 MCP 设置：

```json
{
  "mcpServers": {
    "creator-worktable": {
      "command": "python",
      "args": ["D:/创作工作台/backend/mcp_server.py"],
      "env": { "PYTHONIOENCODING": "utf-8" }
    }
  }
}
```

Windows 上建议把 `command` 写成 Python 的绝对路径（例如
`D:/miniconda/MiniConda/python.exe`），避免客户端找不到解释器。

### 已实现的方法

| 方法 | 说明 |
|---|---|
| `initialize` | 返回协议版本、`tools` / `resources` 能力、使用提示 |
| `tools/list` | 15 个工具，带 `readOnlyHint` 注解 |
| `tools/call` | 调用工具，返回文本 + `structuredContent`，业务错误走 `isError` |
| `resources/list` | 6 篇说明书 |
| `resources/read` | `worktable://knowledge/<file>.md` |
| `ping` | 心跳 |

### 为什么自己实现

MCP 的 stdio 传输就是「一行一个 JSON-RPC 2.0 消息」。服务端只需实现
`initialize` / `tools/list` / `tools/call` 等少数方法，200 行就够；
装官方 SDK 反而多一层依赖，还可能和项目的 Python 环境打架。
更重要的是工具 schema 直接复用 `tools.py`，不会出现「MCP 能调但助手不能调」
的能力漂移。

### 并发注意

MCP 进程与 Web 服务是两个进程，共用同一个 SQLite（已开 WAL + busy_timeout
30 秒）。写操作（建下载、导入）只写任务表，实际执行仍由 Web 进程的任务引擎
消费，因此不会出现两个进程抢同一份工作。

---

## 六、和外部模型的关系

| 用途 | 默认 | 可换 |
|---|---|---|
| 剧本 / 分镜 / 对话 | Claude Opus（Anthropic 原生） | OpenAI / DeepSeek / Kimi / 通义 / 智谱 / 任意 OpenAI 兼容端点 |
| 分镜配图 | gpt-image-1 | 通义万相 / 硅基流动 Kolors / 自定义 |

配置在「设置 → AI 创作」。协议差异（Anthropic 的 `tool_use`/`tool_result`
块结构 vs OpenAI 的 `tool_calls`/`role=tool`）由 `llm.py` 里的
`_to_anthropic_messages` / `_to_openai_messages` 统一翻译，上层循环
只处理中立消息结构。
