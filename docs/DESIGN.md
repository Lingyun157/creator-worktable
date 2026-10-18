# 创作者多功能工作台 · 架构设计文档

| 项目 | 说明 |
|---|---|
| 文档版本 | V1.0 |
| 对应 PRD | 《创作者多功能工作台产品需求文档》V1.0 |
| 对应接口契约 | `docs/API.md` V1.0 |
| 技术栈 | FastAPI 0.115 · SQLAlchemy 2.0 · Alembic · Celery 5 + Redis · Vue 3 + Vite + Element Plus |

> 本文说明「为什么这样设计」与「模块之间如何协作」；接口细节一律以 `docs/API.md` 为准。

---

## 一、设计约束与取舍

PRD 的核心诉求是**轻量化本地工作台**，这决定了四条硬约束，也决定了几乎所有设计取舍：

| 约束 | 来源 | 设计响应 |
|---|---|---|
| 纯本地运行，不上传任何素材/链接/创作数据 | PRD 5.2-1 | 服务只监听 `127.0.0.1`；全部数据落 SQLite 与本地目录；元数据采集只走本地 ffprobe；无任何外发埋点 |
| 目标用户是个人创作者，不愿折腾环境 | PRD 1.3 | 依赖「能装就真用、没装就降级」，任何外部依赖缺失都不得导致服务不可用或功能白屏 |
| 平台规则多变 | PRD 8-1 | 解析层可插拔，平台差异被限制在单个 parser 文件内 |
| 万级素材、批量任务不卡界面 | PRD 5.1-2/3 | 检索走索引列 + SQL 聚合；重活一律进后台任务；进度走 WebSocket 增量推送 |

### 关键技术选型对比

**① 队列：Celery+Redis vs 纯进程内线程池**
选 Celery 是为了长期可扩展（多 worker、任务可观测、可重试），但纯 Celery 会让「没装 Redis 就用不了」成为新的入门门槛。最终方案是**抽象出统一的 `submit_task(task_id)` 入口**，由 `WORKTABLE_TASK_BROKER=auto` 运行时探测 Redis 决定走哪条路：

```
业务代码 → submit_task() ─┬─ celery  → celery_app.send_task("worktable.run_task")
                          └─ inline  → ThreadPoolExecutor.submit(execute_task)
                                      （投递失败也会自动降级，任务绝不丢失）
```

两条路的执行逻辑完全同一份代码（`tasks/runner.py::execute_task`），所以行为一致、无需分支测试。

**② 进度推送：Celery 模式下 worker 在独立进程**，无法直接推给 API 进程的 WebSocket。方案是事件总线双通道：`publish()` 在 Celery 模式下走 Redis pub/sub，API 进程的后台协程订阅后再扇出给本地订阅者；inline 模式下直接线程安全入队。上层业务只调 `bus.publish()`，不感知差异。

**③ 无 yt-dlp 时怎么办**：不做「假下载」。解析返回结构化的模拟数据并显式标记 `is_mock=true`（用于联调 UI），下载任务则成功结束但**不写任何文件**，并在 `result.message` 与 `download_records.is_mock` 中说明原因。这样既保证接口链路可跑通，又不会用垃圾文件污染用户的素材库。

---

## 二、分层结构

```
api/v1/*            路由层：只做参数绑定、调用服务、包统一响应体；不含业务规则
schemas/*           契约层：Pydantic v2 模型，与 docs/API.md 一一对应
services/*          业务层：事务边界、领域规则、跨模块编排
tasks/*             执行层：任务生命周期、进度/控制点、任务实现
db/*                持久层：ORM 模型与会话
core/*              基础层：配置、枚举、错误码、统一响应、日志、文件工具
```

依赖方向严格单向：`api → services → (db, core)`，`tasks → services`。`services` 之间允许同层调用，但不允许反向依赖 `api`。

### 各层职责边界（判断标准）

- **路由层**只做三件事：接收并校验入参、调服务、`ok(data, request=request)`。任何 `if 业务条件` 都不应出现在这里（例外：需要 201/202 状态码时用 `JSONResponse` 包装）。
- **服务层**是唯一写事务的地方。方法要么自己 `commit`，要么显式声明 `commit=False` 交由调用方提交（如 `create_material`，供后台任务批量提交降低 IO）。
- **执行层**不直接抛异常给用户，而是把异常翻译成任务状态 + 错误码，再广播事件。

---

## 三、数据模型

9 张表，全部在 `app/db/models.py`：

```
categories ──1:N──> materials <──M:N──> tags
                       │
                       └─N:1─ download_records ──1:1── tasks ──0:1── backups
                                                       │
                                                  activity_logs（操作动态）
                                                  settings（KV 配置）
```

### 几个刻意的设计

**1. 单任务表 vs 多任务表**
所有任务类型（下载/导入/转换/截取/分离/压缩/字幕/裁剪/备份/查重）共用一张 `tasks` 表，用 `type` 区分、`params`/`result` 存 JSON。理由是前端的「任务中心」需要一个统一的列表与计数，分表会导致每次查询都要 UNION；且各类型的公共字段（进度、速度、重试、父子关系）重合度极高。

**2. 父子任务靠 `parent_task_id` 自关联**
合集下载会产生「1 父 + N 子」。子任务做完自己的活，父任务不占执行器线程，而是由 `TaskService._refresh_parent()` 在每次子任务状态变更时重算进度；全部结束时聚合产出。这样避免了「父任务阻塞等待子任务」在有限并发下的死锁风险。

**3. 文件指纹 = 大小 + 首 4MB + 尾 4MB 的 SHA256 前 16 位**
PRD 要求万级素材查重不卡顿，全文件哈希不可接受。首尾采样对视频/音频足够判别重复（同源重复下载的头尾必然一致），且指纹列为索引，查重退化为一次 `GROUP BY ... HAVING COUNT(*)>1`。

**4. `download_records.requested_quality` 与 `quality` 分离**
请求 4K 但平台只有 1080P 时会发生降级。记录两个值，前端才能如实展示「你请求了 4K，实际落地 1080P」，而不是悄悄骗用户。

**5. SQLite 开启 WAL + `busy_timeout=30s`**
下载 worker 线程与 API 请求线程会并发写库。WAL 让读写不互斥，`busy_timeout` 兜底写写冲突，实测 3 并发任务 + 前端轮询不出现 `database is locked`。

---

## 四、核心流程

### 4.1 解析 → 下载 → 入库

```
POST /parse
  └─ resolve_short_url()          展开 b23.tv / v.douyin.com
  └─ detect_platform()            正则命中 bilibili / douyin，未命中抛 20002
  └─ parse_with_fallback()        原生 API → yt-dlp → MockParser（三级降级）
       ├─ BilibiliApiParser       直连 x/web-interface/view + x/player/playurl
       │                          无需 Cookie；拿到 bvid/cid 与渐进式 MP4 直链
       ├─ YtDlpParser             B站/抖音通用，抖音需要 Cookie
       └─ MockParser              全部失败才降级，结果标记 is_mock=true
  └─ 结果缓存 5min + 签发 parse_token(10min)

POST /downloads
  └─ 取 parse_token 对应结果（或就地解析）
  └─ 按 collection.all/indexes 选定分集
  └─ 每条分集：建 DownloadRecord（params 存重试所需全部参数 + item_extra）→ 建 Task → enqueue
  └─ 分集 ≥2：先建父任务并直接置 running（不入队）

worker: handle_download()
  └─ ① B站 原生通道：item_extra 里有 bvid/cid 时直连取流
  │    · 渐进式 MP4，无需 ffmpeg 合流 → 未装 ffmpeg 也能真实下载
  │    · CDN 中途断流时按 HTTP Range 断点续传（最多 6 次，指数退避，每次重解析直链）
  └─ ② yt-dlp 通道：原生失败时的兜底
  └─ ③ 模拟模式：两条真实通道都不可用，不产文件、写清原因后成功返回
  └─ 目录决策：自定义 save_dir > 平台分类 > 类型分类 > 分类名子目录
  └─ 文件名：render_naming_template() → 非法字符替换 + 超长截断加哈希
  └─ 循环内 check_control() 支持暂停/取消；进度每 1.5s 提交一次数据库
  └─ 收尾：重命名 → ffprobe 探测 → ffmpeg 抽帧生成封面 → 入库 → 回写记录
```

**为什么 B站 要单独写原生通道**：yt-dlp 的 B站 适配在部分网络环境会被风控拦截（HTTP 412），
而 B站 公开接口在**无 Cookie** 情况下依然可用，且返回的是**渐进式 MP4**（单文件、不需要合流）。
这带来三个收益：不依赖外部二进制、在未装 ffmpeg 的机器上也能真实下载、解析耗时通常 < 1s。
抖音则相反：已改为签名请求（`a_bogus`），分享页也不再内联 `_ROUTER_DATA`，**必须配置 Cookie**，
因此抖音没有原生通道，直接走 yt-dlp。

**进度与控制的实现方式**：任务不是「直接杀掉」，而是**协作式**的。`TaskContext.check_control()` 在
每个下载分片、每个 ffmpeg 进度行被调用：读到 `control_flag=pause` 就地把状态置 paused 并 sleep 轮询，
读到 `cancel` 抛 `TaskCanceledError` 由 runner 统一收尾。这样暂停/继续不会留下半截损坏的文件。

**进度可见性**：`TaskContext.progress()` 按 1.5s 节流 `commit()`，而不只是 `flush()`。
只 flush 不 commit 时进度停留在未提交事务里，API 进程（独立连接）读到的一直是旧值，
表现为「WebSocket 有进度、但刷新页面/轮询接口进度条不动」。

### 4.2 重复素材处理

```
扫描：SELECT fingerprint, COUNT(*), SUM(size) FROM materials
      WHERE fingerprint != '' GROUP BY fingerprint HAVING COUNT(*) > 1
      → 支持 all / category(含子孙) / ids 三种范围，作为异步任务执行

推荐保留：keep_highest_quality 优先比较 quality 档位权重 → 分辨率 → 体积
合并：保留项承接被删项的标签与备注（合并为一条），可选删物理文件
清理：默认 dry_run=true 只预演；真删时默认只删记录不删文件（物理删除需显式 delete_files）
```

### 4.3 数据清理

`POST /settings/cleanup` 支持 6 个目标：`temp`、`cache`、`orphan_db`、`missing_files`、`duplicates`、`old_tasks`。所有目标统一返回 `{count, bytes, description}`，并且**默认预演**——这是破坏性操作的默认安全姿势，前端必须先展示预演结果再让用户确认执行。

---

## 五、错误处理

三层收敛：

```
service 抛 AppError(code, message)         ← 带业务码的受控异常
        ↓
core/errors.register_exception_handlers    ← 统一转成 {code,message,data,request_id}
        ↓
http_status_for(code)                      ← 业务码 → HTTP 状态码映射
```

- 所有 `AppError` 都在 `core/constants.ERROR_MESSAGES` 里有默认文案，调用方只需给更具体的场景描述。
- 未捕获异常统一为 `90001`，响应体不泄露堆栈，完整堆栈写日志并带 `request_id`（同时回写 `X-Request-Id` 头），用户提供该 ID 即可定位。
- `detail` 字段只进日志不出响应，用于携带底层错误（如 yt-dlp 的 stderr 尾部）。
- 前端判定成功只认 `code === 0`，不依赖 HTTP 状态码——两层信息各司其职。

---

## 六、性能设计

| 关注点 | 措施 |
|---|---|
| 链接解析 ≤ 2s（PRD 5.1-1） | 解析结果 5 分钟缓存 + `parse_token` 复用，避免下载时二次解析；短链展开失败不阻塞 |
| 万级素材检索 ≤ 500ms | `title`/`author`/`category_id`/`fingerprint`/`media_type`/`created_at` 建索引；列表与 facets 全部 SQL 聚合，不做内存遍历 |
| 素材体积统计 | `SUM(file_size)` 走 SQL；只在查重时读首尾分片 |
| 预览不卡顿 | HTTP Range 分段流式返回，视频/音频无需等全文件；缩略图落盘缓存（`cache/thumbnails/mat_{id}_{w}x{h}.jpg`） |
| 批量任务不卡界面 | 全部走后台执行器；WS 进度 500ms 节流（`TaskContext.progress` 内做时间窗判断） |
| 万级任务表 | `tasks.created_at`、`status`、`type` 建索引；`clear-finished` 按时间条件批量删除 |

---

## 七、可扩展点

| 要加什么 | 改哪里 | 是否触及既有代码 |
|---|---|---|
| 新平台（小红书、快手…） | 新增 `services/parsers/xxx.py` 子类 + 在 `registry.PARSER_CLASSES` 与 `constants.Platform` 登记；有公开接口的再登记到 `NATIVE_PARSER_CLASSES` 走原生通道 | 仅注册表两处 |
| 新工具（如去水印、变速） | `task_service` 加 handler → `tasks/jobs.py` 的 `HANDLERS` 登记 → `tool_service` 加提交方法与可用性声明 | 三处登记，无分支改动 |
| 新任务类型 | `constants.TaskType` + `jobs.HANDLERS` + runner 无需改动 | 数据驱动 |
| 换数据库 | 改 `WORKTABLE_*` 的 db_url；模型已是 SQLAlchemy 2.0 声明式，无 SQLite 专有语法（`render_as_batch` 已为 SQLite 迁移预留） | 仅配置 |
| 云端备份 / AI 分类（P2） | 新增 service + 路由，复用现有任务引擎与素材表 | 纯新增 |

---

## 八、已知限制

1. **抖音必须配置 Cookie**：抖音已全面改为签名请求（`a_bogus`），分享页也不再内联 `_ROUTER_DATA`，无 Cookie 时平台直接返回「Fresh cookies are needed」。B站 不受影响（原生通道无需 Cookie）。
2. **B站 无 Cookie 最高 720P**：平台按账号权限下发画质，请求 4K/1080P 会被自动降级到 720P，`download_records` 会同时记录请求值与落地值，不欺骗用户。
3. **模拟模式不产文件**：所有真实通道都不可用时不写任何文件，这是刻意的诚实降级，不是缺陷。
4. **Premiere 无法生成 `.prproj`**：工程文件格式非公开稳定，降级为生成素材清单（`fallback: true`），剪映则完整支持草稿写入。
5. **暂停的粒度**：协作式控制点意味着暂停最多延迟一个分片/一行进度；不会中断正在进行的 ffmpeg 帧编码，但会在下一次进度回调时立刻暂停。
6. **`DELETE /tasks/{id}` 不删素材文件**：任务与素材是两个生命周期，物理删除统一收口在素材库，避免误删。
7. **单机单实例**：SQLite + 本地路径决定了不适合多实例部署；这是 PRD「纯本地」定位的必然结果。
8. **平台接口随时可能变更**：B站 原生通道依赖 `x/web-interface/view` 与 `x/player/playurl` 两个公开接口，抖音依赖 yt-dlp 的适配。`tests/test_bilibili_api.py` 中的联网用例会在接口变更时立刻失败，作为预警。

---

## 九、验证方式

| 层次 | 手段 | 结果 |
|---|---|---|
| 依赖 | `backend/scripts/check_deps.py` | 列出每个外部依赖的可用性与版本 |
| 单元/集成 | `cd backend && python -m pytest -q` | **82 个用例全部通过**（临时数据目录隔离，不污染运行数据） |
| 端到端 | 启动服务后 `python scripts/verify_api.py` | **61 项断言全部通过**（解析、任务、素材、查重、工具、备份、设置、统计、SPA 托管） |
| 前后端契约 | 启动服务后 `python scripts/check_contract.py` | **前端 68 个接口调用 100% 命中后端路由**，无「调用不存在的接口」 |
| 实时推送 | WebSocket 冒烟 | 收到 `snapshot → task.created → task.progress → task.finished` 序列 |
| 前端构建 | `npx vue-tsc --noEmit` + `npm run build` | 类型检查零错误；构建成功，产物由后端 `/` 托管并可加载全部 assets |
| 接口契约 | `/api/v1/openapi.json`、`/docs` | 已注册 90 条路由，OpenAPI 可访问 |

### 验证环境说明

上述结果在**未安装 ffmpeg、未运行 Redis** 的机器上取得，因此同时验证了降级路径：
工具类接口返回 `50001` 并给出依赖提示、任务由进程内线程池执行、媒体处理相关能力按预期置灰。
安装 `yt-dlp` 后重新验证：解析发起了真实网络请求（1.8s 内返回），
平台风控返回 `412` 时按设计降级为模拟结果并给出可行动的 Cookie 配置提示，
下载任务如实报告失败而非伪造成功——`verify_api.py` 对这类预期降级判定为通过。
