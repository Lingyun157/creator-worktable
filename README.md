# 创作者多功能工作台

> 面向 B站 / 抖音创作者的**轻量化本地创作工作台**：一键下载、统一素材管理、内置创作工具，全程本地运行。
>
> 技术栈：**FastAPI + SQLAlchemy 2.0 + Alembic + Celery/Redis + Vue 3 + Vite + Element Plus**

---

## 目录

- [功能概览](#功能概览)
- [技术架构](#技术架构)
- [快速开始](#快速开始)
- [打包为 Windows 桌面版](#打包为-windows-桌面版)
- [目录结构](#目录结构)
- [AI 能力：成片 / 助手 / MCP](#ai-能力成片--助手--mcp)
- [接口文档](#接口文档)
- [配置项](#配置项)
- [外部依赖与降级策略](#外部依赖与降级策略)
- [测试与自检](#测试与自检)
- [常见问题](#常见问题)
- [合规声明](#合规声明)

---

## 功能概览

对应 PRD 第三章，全部 P0 与 P1 功能已实现：

| 模块 | 能力 | 对应接口 |
|---|---|---|
| **双平台下载** | B站 / 抖音链接解析（支持短链、合集、分P、UP主作品）、视频/音频/封面三选、720P~4K 清晰度选择、批量导入、队列下载、暂停/继续/取消/重试、智能命名、按平台自动分类归档 | `POST /parse` `POST /downloads` |
| **下载记录管理** | 全量历史记录、按状态/平台/类型/关键字/时间筛选、失败原因展示、重新下载、打开文件位置、删除记录（可选删文件） | `GET /downloads` |
| **个人智能素材库** | 自动同步下载素材 + 手动导入本地文件/目录、分类树（支持三级/拖拽排序）、多标签绑定、模糊检索（标题/标签/作者/备注/时间/类型）、在线预览（HTTP Range）、缩略图、重复检测与合并、备注、批量操作 | `GET /materials` `POST /materials/batch` |
| **素材备份与复用** | 一键打包备份（zip / 目录复制，可含元数据）、打开文件夹、复制路径、导入剪映 / Premiere | `POST /backups` |
| **创作工具集** | 格式转换、片段截取（快速/精确）、音视频分离、画质压缩（CRF / 目标体积）、批量时长统计、字幕提取、封面裁剪（B站 16:9 / 抖音 9:16） | `POST /tools/*` |
| **全局基础功能** | 自定义存储路径、任务中心实时进度（WebSocket）、数据清理（临时/缓存/孤儿/丢失/重复/历史任务）、版本检查、免责声明 | `GET /settings` `WS /ws/tasks` |
| **AI 成片与助手** | 一句话生成剧本/分镜/配图并渲染成片；对话式助手通过 15 个工具直接操作素材、下载、工具与任务；内置知识库检索；对外提供 MCP 服务器 | `POST /agent/generate` `POST /agent/chat` |
| **界面皮肤预设** | 「爱弥斯主题 / 自定义皮肤 / 原生简洁」三档即时切换（顶栏笔刷按钮或设置页）；自定义皮肤可上传 12 类素材并调整品牌配色，未上传的槽位自动回落到内置素材 | `GET /skin/assets` `POST /skin/upload` | |

> **DIY 皮肤**：项目根的 `自定义皮肤/` 就是素材库，首次启动会生成 `素材规格.md`
> （12 个槽位的建议尺寸、文件名、制图要求）。可以直接按槽位命名往里丢图，
> 也可以在「设置 → 界面与更新」逐项上传；支持 PNG / WebP / JPG，单张 ≤ 12MB。
> 预设选择记在后端 `system.skin`，本机另有 localStorage 首屏缓存。

---

## 技术架构

```
┌──────────────────────────────────────────────────────────────────┐
│  Vue 3 SPA（frontend/）                                           │
│  Element Plus · Pinia · Vue Router · Axios · ECharts             │
│  六个页面：首页 / 视频下载 / 素材库 / 创作工具 / 下载记录 / 设置        │
└───────────────┬──────────────────────────────────────────────────┘
                │ REST /api/v1/*  +  WebSocket /api/v1/ws/tasks
┌───────────────▼──────────────────────────────────────────────────┐
│  FastAPI 应用（backend/app/）                                     │
│  ├── api/v1/       11 个路由模块，约 60 个端点                     │
│  ├── schemas/      Pydantic v2 请求/响应模型（契约层）              │
│  ├── services/     业务服务（解析/下载/素材/查重/工具/备份/设置/统计）  │
│  ├── tasks/        任务引擎（Celery 或进程内线程池 + 事件总线）        │
│  ├── db/           SQLAlchemy 2.0 模型与会话（WAL 优化）            │
│  └── core/         配置、错误码、统一响应、日志、文件工具              │
└──────┬────────────────────────────────┬──────────────────────────┘
       │                                │
┌──────▼─────────┐            ┌─────────▼──────────────┐
│ SQLite（WAL）   │            │ Celery + Redis         │
│ 9 张表          │            │ （缺失时自动降级为       │
│ alembic 迁移    │            │  进程内 ThreadPool）    │
└────────────────┘            └────────────────────────┘
       │
┌──────▼───────────────────────────────────────────────────────────┐
│ 外部可选依赖：yt-dlp（真实解析下载）· ffmpeg/ffprobe（媒体处理）      │
│               faster-whisper（字幕提取）· Pillow（图片处理）        │
└──────────────────────────────────────────────────────────────────┘
```

### 关键设计

1. **接口文档先行**：`docs/API.md` 是后端路由、Pydantic Schema、前端 API 封装、pytest 用例的共同契约，实现与文档冲突时先改文档。
2. **解析器可插拔**：`services/parsers/` 下的 `BaseParser` + 注册表，新增平台只需写一个子类并登记；平台规则变动只影响单个文件（PRD 第八章风险 1）。
3. **依赖优雅降级**：yt-dlp 缺失 → 解析走模拟模式并明确标记 `is_mock`，**绝不伪造素材文件**；Redis 缺失 → 任务改由进程内线程池执行；ffmpeg 缺失 → 工具卡片置灰并给出配置引导（错误码 `50001`）。
4. **任务状态机集中管理**：所有任务类型共用 `TaskService` 的状态流转、进度广播、父子任务聚合、失败重试，HTTP 层与执行器语义一致。
5. **实时进度**：执行器在下载/转码循环中回调 `ctx.progress()` 与 `ctx.check_control()`；进度经事件总线推给 WebSocket，Celery 模式下通过 Redis pub/sub 跨进程转发，并做 500ms 节流。

---

## 快速开始

### 环境要求

| 项目 | 版本 |
|---|---|
| Python | 3.10+（已在 3.13 验证） |
| Node.js | 18+（仅前端构建/开发需要，已在 v24 验证） |
| 操作系统 | Windows 10/11、macOS（已在 Windows 11 验证） |

### 一键启动（Windows）

```bat
start.bat
```

脚本会自动检查 Python、安装缺失依赖、检测前端产物，然后启动服务并打开浏览器。

### 手动启动

```bash
# 1) 后端依赖
cd backend
python -m pip install -r requirements.txt

# 2) 初始化数据库（首次会自动建表 + 写入内置分类与默认设置）
alembic upgrade head          # 或直接启动服务，启动时自动建表

# 3) 启动后端
python -m app.main
#    服务：http://127.0.0.1:8788
#    文档：http://127.0.0.1:8788/docs
#    端口被占用会自动顺延，实际地址以终端输出为准

# 4) 前端（二选一）
cd ../frontend
npm install && npm run build   # 构建产物由后端直接托管，刷新 http://127.0.0.1:8788 即可
npm run dev                    # 或启动开发服务器 http://127.0.0.1:5173（已配置代理到 8788）
```

### 使用 Celery + Redis（可选，推荐批量下载场景）

```bash
# Worker 单独部署（并发数与设置项 download.max_concurrent 保持一致）
cd backend
celery -A app.tasks.celery_app:celery_app worker --loglevel=info --pool=threads --concurrency=3
```

> Redis 不可用时无需任何改动，服务会自动降级为进程内线程池执行，进度仍可实时推送。

---

## 打包为 Windows 桌面版

给不装 Python / Node 的人使用时，打包成免安装目录版，双击即用。

```powershell
# 1) 首次需要：生成独立 yt-dlp（外网可达时可跳过，直接用官方 exe 放到 bin/）
powershell -ExecutionPolicy Bypass -File tools\build-ytdlp.ps1

# 2) 打包（自动构建前端 → PyInstaller → 装配外部工具 → 压缩 zip）
powershell -ExecutionPolicy Bypass -File scripts\build-exe.ps1
```

产物：

```
release/
├── CreatorWorktable/                  ← 整个文件夹即可分发
│   ├── CreatorWorktable.exe           ← 双击启动（自动开浏览器）
│   ├── 使用说明.txt                    ← 给使用者看的说明
│   ├── _internal/                     ← Python 运行时 + 前端 + 内置知识库
│   └── bin/                           ← ffmpeg / ffprobe / yt-dlp / node
└── CreatorWorktable-win64-<日期>.zip  ← 约 200MB，直接发这个
```

构建参数：

| 参数 | 说明 |
|---|---|
| `-PythonExe <path>` | 指定构建用解释器。**不同环境装的包不同，会直接改变产物体积** |
| `-FfmpegDir <path>` | ffmpeg 所在目录，默认从 PATH 查找 |
| `-NodeDir <path>` | Node 运行时目录，默认从 PATH 查找；缺失时 AI 成片需系统 Node |
| `-SkipFrontend` | 复用已有 `frontend/dist`，不重新构建前端 |
| `-SkipZip` | 只产出目录，不压缩 |

### 打包相关的关键设计

1. **onedir 而非 onefile**：本项目携带 ffmpeg/ffprobe（约 190MB），单文件模式每次启动都要解压到临时目录，首次启动常需 20~40 秒，且极易被杀软误报。

2. **只读资源与可写数据严格分离**（`backend/app/core/paths.py`）：

   | 目录 | 冻结态位置 | 用途 |
   |---|---|---|
   | `BUNDLE_DIR` | `_internal/` | 前端产物、内置知识库、Remotion 模板，**只读** |
   | `RUNTIME_DIR` | exe 所在目录 | 数据库、素材、日志、缓存，**可写且用户可见** |

   若把数据目录指向 `_MEIPASS`，程序退出即丢数据 —— 这是打包后最常见的坑。

3. **外部工具优先级**：`bin/`（随包）→ 系统 PATH → 历史安装位置。用户想升级 yt-dlp，直接替换 `bin/yt-dlp.exe` 即可，无需重装。

4. **杜绝伪依赖**：冻结态下 `sys.executable` 是本程序 exe，`python -m yt_dlp` 会再次拉起自己。该分支已显式拦截并抛出明确异常（`app/services/parsers/ytdlp.py`）。

5. **excludes 要写狠**：构建机环境未必干净。本机 conda 环境装有 torch / playwright，一处漏写曾把产物从 500MB 撑到 4.1GB。`build-exe.ps1` 会在产物超过 700MB 时告警。

---

## 目录结构

```
创作工作台/
├── docs/
│   ├── API.md                     ← 接口文档（开发契约，第一交付物）
│   └── DESIGN.md                  ← 架构与设计说明
├── backend/
│   ├── app/
│   │   ├── main.py                FastAPI 入口（中间件 / 静态托管 / lifespan）
│   │   ├── core/                  配置 · 枚举与错误码 · 统一响应 · 日志 · 文件工具
│   │   ├── db/                    ORM 模型 · 会话（WAL）· 种子数据
│   │   ├── schemas/               Pydantic v2 模型（13 个模块，124 个模型）
│   │   ├── services/
│   │   │   ├── parsers/           base / bilibili / douyin / mock / ytdlp / registry
│   │   │   ├── download_service.py     下载任务与记录
│   │   │   ├── material_service.py     素材库（入库/检索/批量/导入/统计）
│   │   │   ├── dedup_service.py        重复检测与清理
│   │   │   ├── tool_service.py         创作工具提交与可用性探测
│   │   │   ├── backup_service.py       备份
│   │   │   ├── category_service.py     分类树
│   │   │   ├── tag_service.py          标签
│   │   │   ├── settings_service.py     设置项（键/默认值/校验）
│   │   │   ├── storage_service.py      存储校验与数据清理
│   │   │   ├── stats_service.py        首页统计与操作动态
│   │   │   ├── system_service.py       健康检查 / 版本 / 免责声明
│   │   │   ├── media.py                ffmpeg / ffprobe / Pillow 封装
│   │   │   ├── parse_service.py        解析缓存与解析凭证
│   │   │   └── fingerprint.py          去重指纹
│   │   ├── tasks/                 Celery 应用 · 引擎选择 · 事件总线 · 执行器 · 任务实现
│   │   └── api/v1/                12 个路由模块
│   ├── alembic/                   数据库迁移
│   ├── scripts/
│   │   ├── check_deps.py          依赖自检
│   │   ├── check_contract.py      前后端契约交叉核验
│   │   └── verify_api.py          端到端联调自检（61 项断言）
│   ├── tests/                     pytest 用例（82 个）
│   └── requirements.txt
├── frontend/                      Vue 3 + Vite SPA
│   ├── src/{api,components,layouts,router,stores,styles,types,utils,views}
│   ├── scripts/check-components.mjs  Element Plus 组件静态检查
│   └── dist/                      构建产物（FastAPI 托管）
├── scripts/                       dev.ps1 · build.ps1 · migrate.ps1 · smoke-render.ps1
├── start.bat                      一键启动
└── README.md
```

---

## AI 能力：成片 / 助手 / MCP

三层能力共用同一份工具注册表与知识库，详见 [docs/AGENT.md](docs/AGENT.md)。

| 能力 | 入口 | 说明 |
|---|---|---|
| 成片流水线 | 页面「AI 智能成片 → 成片流水线」 | 一句话 → 剧本 → 分镜 → 配图 → Remotion 渲染 MP4，异步任务可关页面 |
| 对话助手 | 页面「AI 智能成片 → 助手」 | 模型自行选工具，真实执行查素材、建下载、跑补帧、看任务；写操作可在设置里关掉 |
| MCP 服务器 | `python backend/mcp_server.py` | 把 15 个工具和 6 篇说明书暴露给 Claude Desktop / Cursor 等外部客户端 |

```bash
# 生成可直接粘贴到 MCP 客户端的配置
python backend/mcp_server.py --print-config
```

知识库在 `backend/app/services/agent/knowledge/`，用「中文二元组 + BM25」检索，
零依赖、离线可用；可在「设置 → AI 创作」追加自己的 `.md` 目录一起检索。

---

## 接口文档

**`docs/API.md`** 是完整接口契约，包含：

- 通用约定（统一响应体、HTTP 状态码映射、分页、时间与路径规范、幂等与并发）
- 枚举字典与完整错误码表（10xxx ~ 90xxx，约 30 个业务错误码）
- 全部数据模型（ParseResult / Material / Task / DownloadRecord / Category / Tag / Backup）
- 11 组接口、约 60 个端点的请求参数、响应结构、错误场景
- WebSocket 事件协议与重连约束
- 设置项字典与命名模板占位符

运行时可直接访问 **Swagger UI（`/docs`）** 或 **ReDoc（`/redoc`）** 在线调试。

---

## 配置项

进程级配置通过 `backend/.env` 覆盖（模板见 `.env.example`）；面向用户的可调项存放在数据库 `settings` 表，通过「设置」页或 `PUT /api/v1/settings` 修改。

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `WORKTABLE_HOST` / `WORKTABLE_PORT` | `127.0.0.1` / `8788` | 监听地址与端口（默认避开 8000，酷狗等软件会占用） |
| `WORKTABLE_DATA_DIR` | `backend/data` | 数据库、缓存、临时文件、日志目录 |
| `WORKTABLE_DEFAULT_DOWNLOAD_DIR` | `~/Documents/创作工作台素材` | 默认下载目录 |
| `WORKTABLE_TASK_BROKER` | `auto` | `auto` / `celery` / `inline` |
| `WORKTABLE_REDIS_URL` | `redis://127.0.0.1:6379/0` | Celery broker |
| `WORKTABLE_MAX_CONCURRENT` | `3` | 并发任务数 |
| `WORKTABLE_FFMPEG_PATH` / `WORKTABLE_YTDLP_PATH` | 空（自动探测 PATH） | 外部可执行文件路径 |
| `WORKTABLE_MOCK_MODE` | `false` | 强制模拟模式（离线演示 / 自动化测试） |

---

## 外部依赖与降级策略

| 依赖 | 用途 | 缺失时行为 |
|---|---|---|
| **B站公开接口** | B站解析与下载的**原生通道**（`x/web-interface/view` + `x/player/playurl`） | 无需安装任何东西，也无需 Cookie。实测可拿到标题/作者/封面/时长/分P 与渐进式 MP4 直链，无 Cookie 最高 **720P**；不需要 ffmpeg 合流，**在未装 ffmpeg 的机器上也能真实下载**。长连接被 CDN 中断时自动 **HTTP Range 断点续传** |
| **yt-dlp** | 通用解析通道（B站、抖音），作为原生通道失败后的兜底 | B站 仍可走原生通道；抖音在无 Cookie 时不可用。若连原生通道也失败则进入**模拟模式**：解析返回结构化示例数据并标记 `is_mock=true`，下载任务**不产生伪造文件**并说明原因 |
| **抖音 Cookie** | 抖音解析与下载的**必要凭证** | 抖音已改为签名请求，服务端未持有 Cookie 时接口明确要求 `Fresh cookies are needed`。请在「设置 → 下载」填写 `download.cookie_douyin`（浏览器登录后复制），或在软件登录状态下用 yt-dlp 的 `--cookies-from-browser` |
| **ffmpeg / ffprobe** | 格式转换、截取、分离、压缩、字幕、抽帧、元数据探测 | 相关工具卡片置灰并列出 `missing_deps`；调用返回 `50001`；素材入库时跳过时长/分辨率探测（下载与素材库不受影响） |
| **Redis** | Celery broker + 跨进程进度转发 | 自动降级为进程内线程池执行，无需 Redis 也能跑通全部任务；恢复 Redis 后重启服务即自动启用 |
| **faster-whisper** | 字幕提取 | 字幕工具置灰，返回 `50001` |
| **Pillow** | 封面裁剪、图片缩略图 | 封面裁剪不可用；视频缩略图改由 ffmpeg 抽帧，仍不可用时返回占位图，不报错 |

### 解析通道优先级

```
原生平台接口 (bilibili-api)  →  yt-dlp  →  模拟模式
      ↑ 更快、更稳、B站无需 Cookie         ↑ 全部失败才降级，且绝不伪造文件
```

`POST /parse` 的响应里有 `parse_source` 字段，可直接看出本次数据来自哪条通道。
若平台明确回答「作品不存在 / 无访问权限」，会直接返回 `20004` / `20005`，**不会**用模拟数据掩盖。

> 启动后访问 `GET /api/v1/system/health` 或打开「设置」页即可看到每个依赖的实时可用状态与配置引导。

---

## 测试与自检

```bash
cd backend

# 1) 依赖自检
python scripts/check_deps.py

# 2) 单元 / 集成测试（82 个用例，使用临时数据目录，不污染运行数据）
python -m pytest -q

# 3) 端到端联调自检（需先启动服务，覆盖 61 项断言）
python -m app.main            # 另开终端
python scripts/verify_api.py

# 4) 前后端契约交叉核验（前端调用的每个接口是否真实存在）
python scripts/check_contract.py

# 5) 前端组件静态检查（揪出 Element Plus 里不存在的标签，如 <el-textarea>）
cd ../frontend
node scripts/check-components.mjs

# 6) 页面无头渲染冒烟（用本机 Chrome/Edge 真实渲染六个页面，查白屏与残留标签）
cd ..
powershell -ExecutionPolicy Bypass -File scripts/smoke-render.ps1
```

测试覆盖：解析器降级与平台识别、批量解析部分失败、下载任务全流程与合集父子任务聚合、
素材导入/检索/筛选/更新/批量/校验、HTTP Range 预览、查重扫描与合并、分类树与标签合并、
工具可用性与参数校验、备份打包、设置读写校验、数据清理预演、任务状态机、首页统计。

| 验证项 | 命令 | 结果 |
|---|---|---|
| 依赖可用性 | `python scripts/check_deps.py` | ✅ |
| 后端测试 | `python -m pytest -q` | ✅ 82 passed |
| 端到端联调 | `python scripts/verify_api.py` | ✅ 61/61 |
| 前后端契约 | `python scripts/check_contract.py` | ✅ 68/68 前端调用命中后端路由 |
| 前端组件 | `node scripts/check-components.mjs` | ✅ 无未知 Element Plus 组件 |
| 页面渲染 | `scripts/smoke-render.ps1` | ✅ 六个页面无白屏、无残留标签 |
| 浏览器控制台 | 无头 Chrome `--enable-logging` | ✅ 无报错与警告 |
| 前端类型检查 | `npx vue-tsc --noEmit` | ✅ 零错误 |
| 前端构建 | `npm run build` | ✅ 13.3s，33 个产物文件 |

> **为什么要做组件静态检查与渲染冒烟**：`<el-textarea>` 这类「看起来像但 Element Plus 里并不存在」的标签，
> `vue-tsc` 与 `vite build` 都不会报错，运行时会被 Vue 当成未知自定义元素渲染成**零尺寸空标签**——
> 表现为「输入框不见了、粘不进去、占位示例也不显示」。这两步是目前唯一能自动发现该类问题的手段。

> **PowerShell 脚本编码**：`scripts/*.ps1` 均带 UTF-8 BOM。Windows PowerShell 5.1 会用系统 ANSI 代码页
> （简体中文为 GBK）读取无 BOM 的脚本文件，导致中文注释乱码并报语法错误。

---

## 常见问题

**Q：解析成功但提示「模拟模式」，reason 里写着 `HTTP Error 412` 怎么办？**
A：说明所有真实通道都失败了。B站 已内置**原生接口通道**（无需 Cookie 即可拿到 720P 直链），通常不会走到这一步；若仍出现，请检查网络是否能访问 `api.bilibili.com`。
抖音则**必须配置 Cookie**（已改为签名请求）：在「设置 → 下载」填写 `download.cookie_douyin`（浏览器登录后复制整行 Cookie），或在「设置」中配置 yt-dlp 路径。
**未配置时降级是预期行为**——接口仍返回结构化模拟数据供 UI 联调，不会报 500，也**不会产生伪造的素材文件**。

**Q：下载到一半失败，提示「连接提前关闭」？**
A：B站 CDN 会在长连接传输中途主动断流（实测 51.9MB 的文件在 22MB 处被切断）。原生通道已内置 **HTTP Range 断点续传**：自动从断点续传并指数退避重试最多 6 次，无需人工干预。若反复失败，多半是网络不稳定或该资源被限速。

**Q：为什么选择 4K/1080P 却下载成了 720P？**
A：B站 未登录状态下平台只开放到 720P，服务端会按权限自动降级。下载记录里 `quality` 是实际落地值、`requested_quality` 是请求值，二者不同即说明发生过降级（前端会在同一格显示「1080P ← 请求 4K」）。配置 Cookie 后可解锁更高画质。

**Q：为什么下载成功了但素材库里没有文件？**
A：说明当前处于模拟模式（未安装 yt-dlp）。打开「设置」页查看依赖状态，安装后重启服务即可真实下载。
模拟模式**不会**生成任何占位文件，避免污染素材库。

**Q：需要安装 Redis 吗？**
A：不需要。默认 `auto` 模式会自动探测，未安装时用进程内线程池执行任务，功能和界面完全一致。

**Q：ffmpeg 工具全部置灰怎么办？**
A：到「设置 → 外部工具」填入 ffmpeg 可执行文件路径（或将其加入系统 PATH）后重启服务。

**Q：素材文件被手动删除/移动了怎么办？**
A：调用 `POST /api/v1/materials/verify`（或「设置 → 数据清理」）重新校验，丢失的素材会被标记为 `missing` 并在首页提醒。

**Q：数据库在哪？怎么迁移？**
A：默认 `backend/data/worktable.db`。表结构由 Alembic 管理：
`powershell -File scripts/migrate.ps1 revision "描述"` 生成增量迁移。

---

## 合规声明

1. 本工具**仅面向个人创作者的素材整理、学习与研究**，严禁用于商用搬运、侵权二次创作或任何侵犯原作者权益的行为。
2. 下载素材的版权归原作者及原平台所有，使用者需自行承担因使用素材产生的一切法律责任。
3. 软件**纯本地运行**：不上传任何素材、链接或创作数据（PRD 5.2 安全需求）；无广告、无弹窗、无恶意插件，下载内容不添加任何额外水印。
4. 平台接口规则变动可能导致解析失效，本项目通过可插拔解析器与模拟模式降级保证主流程可用，并预留迭代通道。
