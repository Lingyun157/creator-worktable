# 创作者多功能工作台 · 接口文档（API Reference）

| 项目 | 说明 |
|---|---|
| 文档版本 | V1.0 |
| 对应 PRD | 《创作者多功能工作台产品需求文档》V1.0 |
| 服务根地址 | `http://127.0.0.1:8788`（端口可由 `WORKTABLE_PORT` 覆盖，被占用时自动顺延） |
| 接口前缀 | `/api/v1` |
| 数据格式 | `application/json; charset=utf-8`（文件上传/流式预览除外） |
| 在线调试 | Swagger UI `/docs`、ReDoc `/redoc`、OpenAPI `/api/v1/openapi.json` |
| 前端调用 | Vue3 SPA 生产构建产物由后端 `/` 托管；开发态 Vite `5173` 通过代理访问 `8788` |

> 本文件为**开发契约**：后端路由、Pydantic Schema、前端 API 封装、pytest 用例均以本文件为准。实现与本文件冲突时，先改本文件再改代码。

---

## 目录

1. [通用约定](#一通用约定)
2. [枚举字典](#二枚举字典)
3. [错误码表](#三错误码表)
4. [数据模型](#四数据模型)
5. [系统与合规 System](#五系统与合规-system)
6. [链接解析 Parse](#六链接解析-parse)
7. [下载 Downloads](#七下载-downloads)
8. [任务中心 Tasks](#八任务中心-tasks)
9. [素材库 Materials](#九素材库-materials)
10. [查重 Dedup](#十查重-dedup)
11. [分类 Categories](#十一分类-categories)
12. [标签 Tags](#十二标签-tags)
13. [创作工具 Tools](#十三创作工具-tools)
14. [备份 Backups](#十四备份-backups)
15. [设置 Settings](#十五设置-settings)
16. [首页统计 Stats](#十六首页统计-stats)
17. [WebSocket 实时推送](#十七websocket-实时推送)
18. [附录：设置项字典](#附录设置项字典)

---

## 一、通用约定

### 1.1 统一响应体

除文件流（`stream` / `thumbnail`）与 WebSocket 外，所有接口一律返回：

```json
{
  "code": 0,
  "message": "ok",
  "data": {},
  "request_id": "5f1c9d3e-9a3b-4c1e-8a77-3b6a0f8f0a11"
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `code` | int | 业务码，`0` 表示成功，非 0 见[错误码表](#三错误码表) |
| `message` | string | 人类可读提示，成功为 `ok`，失败为可直接展示给用户的中文原因 |
| `data` | object \| array \| null | 业务数据，失败时为 `null` |
| `request_id` | string | 请求追踪 ID，同时写入响应头 `X-Request-Id`，排查问题时提供此值 |

### 1.2 HTTP 状态码映射

| 业务码区间 | HTTP 状态 | 场景 |
|---|---|---|
| `0` | 200 | 成功 |
| 10001 / 10004 | 422 | 参数校验失败、不支持的媒体类型 |
| 10002 / 20004 / 40001 / 40003 | 404 | 资源不存在 |
| 10003 / 40004 | 409 | 资源冲突（重名、重复） |
| 20001 ~ 20006 / 30005 / 40005 / 50003 | 400 | 业务前置条件不满足 |
| 20005 | 403 | 权限不足、需要登录 |
| 30004 / 50001 | 409 | 当前状态不允许该操作 / 依赖缺失 |
| 30001 ~ 30003 / 50002 / 60001 / 70001 | 500 | 执行期失败 |
| 90001 | 500 | 未捕获内部错误 |

> 前端判定成功一律以 `code === 0` 为准，不依赖 HTTP 状态码。

### 1.3 分页约定

请求参数：

| 参数 | 类型 | 默认 | 约束 | 说明 |
|---|---|---|---|---|
| `page` | int | 1 | ≥1 | 页码，从 1 开始 |
| `page_size` | int | 20 | 1~200 | 每页条数 |

响应 `data`：

```json
{
  "items": [],
  "total": 128,
  "page": 1,
  "page_size": 20,
  "pages": 7
}
```

### 1.4 通用查询参数

| 参数 | 类型 | 说明 |
|---|---|---|
| `keyword` | string | 模糊检索，长度 1~100，自动 trim |
| `sort_by` | string | 排序字段，见各接口说明；非法值回落默认 |
| `order` | string | `asc` / `desc`，默认 `desc` |
| `start_date` | date | `YYYY-MM-DD`，含当天 00:00:00 |
| `end_date` | date | `YYYY-MM-DD`，含当天 23:59:59 |

### 1.5 时间与路径

- 所有时间字段为 **ISO 8601 本地时间**字符串：`2026-10-03T14:22:31`；数据库存 UTC，出参统一转本地时区。
- 所有路径为**绝对路径**，Windows 使用反斜杠并在 JSON 中转义（`D:\\素材\\B站素材`）。
- 时长字段单位为**秒**（float，保留 3 位小数）；体积为**字节**（int）。

### 1.6 幂等与并发

- `POST /downloads`、`POST /tools/*` 支持可选头 `Idempotency-Key`；相同 key 在 10 分钟内重复提交返回同一 `task_ids`，避免前端重复点击产生重复任务。
- 任务状态机变更接口（`pause`/`resume`/`cancel`/`retry`）非幂等：对终态任务再次操作返回 `30004`。

---

## 二、枚举字典

### 2.1 Platform 平台

| 值 | 说明 |
|---|---|
| `bilibili` | B站（含分P、合集） |
| `douyin` | 抖音 |
| `local` | 本地导入素材（无来源平台） |

### 2.2 MediaType 素材类型

| 值 | 说明 |
|---|---|
| `video` | 视频 |
| `audio` | 纯音频 |
| `image` | 图片（封面、截图） |

### 2.3 QualityCode 清晰度

| 值 | 说明 | 备注 |
|---|---|---|
| `original` | 原画质 | 默认，等同平台最高可用 |
| `4k` | 2160P | |
| `1080p` | 1080P | |
| `720p` | 720P | |
| `480p` | 480P | |
| `360p` | 360P | |
| `audio_only` | 仅音频 | 与 `media_type=audio` 搭配 |

实际可选值由解析结果 `qualities[]` 动态给出，**不保证所有平台都支持全部档位**；提交了不被支持的档位时服务端自动降级到最接近的可用档位，并在下载记录的 `quality` 字段回写实际值。

### 2.4 ContentType 链接内容类型

| 值 | 说明 |
|---|---|
| `video` | 单条视频 |
| `part` | B站分P中的一集 |
| `collection` | 合集 / 播放列表 |
| `user_post` | 用户主页作品列表（解析后展开为多条） |

### 2.5 TaskType 任务类型

| 值 | 说明 | 产出 |
|---|---|---|
| `download` | 素材下载 | 素材文件 + `materials` 记录 |
| `import` | 本地素材导入 | `materials` 记录 |
| `convert` | 格式转换 | 新素材文件 |
| `trim` | 片段截取 | 新素材文件 |
| `extract_audio` | 音视频分离 | 新音频文件 |
| `compress` | 画质压缩 | 新素材文件 |
| `subtitle` | 字幕提取 | `.srt` / `.vtt` / `.txt` |
| `crop_cover` | 封面裁剪 | 新图片文件 |
| `backup` | 素材备份 | `.zip` |
| `dedup_scan` | 重复素材扫描 | 分组结果（不落盘） |

### 2.6 TaskStatus 任务状态

状态机：`pending → queued → running → (success | failed | canceled)`，`running → paused → queued`（继续），`failed → queued`（重试）。

| 值 | 说明 | 允许的操作 |
|---|---|---|
| `pending` | 已创建，等待入队 | cancel |
| `queued` | 已入队排队 | pause、cancel |
| `running` | 执行中 | pause、cancel |
| `paused` | 已暂停 | resume、cancel |
| `success` | 成功 | retry（重新执行）、delete |
| `failed` | 失败 | retry、delete |
| `canceled` | 已取消 | retry、delete |

### 2.7 其他枚举

| 枚举 | 取值 |
|---|---|
| `DupStrategy` | `keep_largest`（保留体积最大）、`keep_earliest`（保留最早入库）、`keep_highest_quality`（保留最高清晰度） |
| `ImportMode` | `copy`（复制，默认）、`move`（移动）、`reference`（仅登记不搬运） |
| `BackupScope` | `all`、`categories`、`materials` |
| `BackupFormat` | `zip`、`copy`（原样复制目录树） |
| `EditorTarget` | `premiere`、`jianying` |
| `BatchAction` | `add_tags`、`remove_tags`、`move_category`、`delete` |
| `SubtitleFormat` | `srt`、`vtt`、`txt` |
| `CropMode` | `cover`（裁剪填充）、`contain`（等比缩放留边）、`stretch`（拉伸） |
| `CompressMode` | `crf`（按质量）、`target_size`（按目标体积） |
| `TrimMode` | `fast`（关键帧对齐，秒级完成）、`precise`（精确到帧，需重编码） |

---

## 三、错误码表

### 10xxx 通用

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 10001 | `VALIDATION_ERROR` | 422 | 参数校验失败：page_size 不能大于 200 |
| 10002 | `NOT_FOUND` | 404 | 请求的资源不存在 |
| 10003 | `CONFLICT` | 409 | 资源已存在，操作冲突 |
| 10004 | `UNSUPPORTED_MEDIA` | 422 | 不支持的文件类型：.exe |

### 20xxx 解析

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 20001 | `INVALID_URL` | 400 | 链接格式不正确，请检查后重试 |
| 20002 | `UNSUPPORTED_PLATFORM` | 400 | 暂不支持该平台，当前仅支持 B站 与 抖音 |
| 20003 | `PARSE_FAILED` | 400 | 解析失败：平台返回内容异常 |
| 20004 | `PARSE_NOT_FOUND` | 404 | 作品不存在或已被删除 |
| 20005 | `PARSE_FORBIDDEN` | 403 | 该内容需要登录或存在访问权限限制 |
| 20006 | `PARSE_TIMEOUT` | 400 | 解析超时（超过 20 秒链路预算），请稍后重试 |

### 30xxx 下载与任务

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 30001 | `DOWNLOAD_FAILED` | 500 | 下载失败：连接中断（已自动重试 2 次） |
| 30002 | `DISK_FULL` | 500 | 磁盘空间不足，请清理后重试 |
| 30003 | `TASK_CANCELED` | 500 | 任务已取消 |
| 30004 | `INVALID_TASK_STATE` | 409 | 当前任务状态（success）不支持该操作 |
| 30005 | `QUEUE_FULL` | 400 | 队列已满（上限 200），请等待现有任务完成 |

### 40xxx 素材库

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 40001 | `MATERIAL_NOT_FOUND` | 404 | 素材不存在或已被删除 |
| 40002 | `FILE_MISSING` | 404 | 素材文件已丢失：D:\\素材\\xxx.mp4 |
| 40003 | `CATEGORY_NOT_FOUND` | 404 | 分类不存在 |
| 40004 | `TAG_CONFLICT` | 409 | 标签「风景」已存在 |
| 40005 | `INVALID_PATH` | 400 | 导入路径不存在或不可读 |

### 50xxx 工具集

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 50001 | `TOOL_UNAVAILABLE` | 409 | 该工具不可用：缺少 ffmpeg，请在设置中配置路径 |
| 50002 | `MEDIA_PROCESS_FAILED` | 500 | 媒体处理失败：ffmpeg 返回退出码 1 |
| 50003 | `INVALID_TIME_RANGE` | 400 | 截取区间无效：end 必须大于 start |

### 60xxx / 70xxx / 90xxx

| code | 常量 | HTTP | message 示例 |
|---|---|---|---|
| 60001 | `BACKUP_FAILED` | 500 | 备份失败：目标路径无写入权限 |
| 70001 | `PATH_NOT_WRITABLE` | 500 | 路径不可写：E:\\备份 |
| 70002 | `UPDATE_CHECK_FAILED` | 500 | 版本检查失败：网络不可用 |
| 90001 | `INTERNAL_ERROR` | 500 | 服务内部错误，请查看日志 |

---

## 四、数据模型

### 4.1 ParseResult 解析结果

```json
{
  "platform": "bilibili",
  "url": "https://www.bilibili.com/video/BV1xx411c7mD",
  "content_id": "BV1xx411c7mD",
  "content_type": "video",
  "title": "3分钟看懂量子纠缠",
  "author": {
    "id": "12345678",
    "name": "科普小王",
    "avatar_url": "https://i0.hdslb.com/bfs/face/xxx.jpg"
  },
  "cover_url": "https://i0.hdslb.com/bfs/archive/xxx.jpg",
  "duration": 183.5,
  "description": "本期讲讲量子纠缠的本质……",
  "is_collection": false,
  "items": [
    {
      "item_id": "BV1xx411c7mD",
      "index": 1,
      "title": "3分钟看懂量子纠缠",
      "duration": 183.5,
      "cover_url": "https://i0.hdslb.com/bfs/archive/xxx.jpg",
      "url": "https://www.bilibili.com/video/BV1xx411c7mD",
      "qualities": [
        { "code": "4k", "label": "4K 超清", "format": "mp4", "bitrate": 8000000, "size": 183500000 },
        { "code": "1080p", "label": "1080P 高清", "format": "mp4", "bitrate": 3000000, "size": 69000000 },
        { "code": "720p", "label": "720P 高清", "format": "mp4", "bitrate": 1500000, "size": 34000000 }
      ],
      "available_media_types": ["video", "audio", "image"],
      "watermark_free": true
    }
  ],
  "expires_in": 600,
  "is_mock": false
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `content_type` | enum | 见 [ContentType](#24-contenttype-链接内容类型) |
| `is_collection` | bool | 为 `true` 时 `items` 含全部子项，前端需展示选集/选集下载 |
| `items[].qualities` | array | 该子项可用清晰度，**已按画质从高到低排序**，首项为默认推荐 |
| `expires_in` | int | 解析凭证有效期（秒），超时后需重新解析；下载时服务端会校验 |
| `parse_source` | string | 产出该结果的解析通道：`bilibili-api`（原生平台接口）/ `yt-dlp` / `mock`。前端可据此提示用户当前数据来源 |
| `is_mock` | bool | `true` 表示运行在**模拟模式**（所有真实解析通道均不可用），返回结构化示例数据，仅用于开发联调。**模拟数据绝不出现在真实解析成功时** |

#### 解析通道的优先级

服务端按 `原生平台接口 → yt-dlp → 模拟模式` 依次尝试，任一路成功即返回真实数据：

| 通道 | 适用平台 | 是否需要 Cookie | 说明 |
|---|---|---|---|
| `bilibili-api` | B站 | 否 | 直接调用 B站公开 Web API，可拿到标题/作者/封面/时长/分P 与**渐进式 MP4 直链**。无 Cookie 时实测最高 **720P**（qn=64），更高画质由平台按账号权限自动降级 |
| `yt-dlp` | B站、抖音 | 抖音必须 | 通用通道。B站 适配在部分网络环境会被风控拦截（HTTP 412） |
| `mock` | — | — | 前两者均失败时的降级，`is_mock=true` |

**错误语义**：若平台明确回答「作品不存在 / 无访问权限」，直接抛 `20004` / `20005`，**不会**降级为模拟数据——这类结论是确定的，用示例数据掩盖会误导用户。

**清晰度与降级**：B站 无 Cookie 时通常只能取到 720P/360P，请求更高档位时服务端返回实际档位，`download_records.quality` 记录落地值、`requested_quality` 记录请求值；`items[].qualities[]` 中的 `size` 为该档位预估体积。

### 4.2 Material 素材

```json
{
  "id": 1024,
  "title": "3分钟看懂量子纠缠",
  "author": "科普小王",
  "platform": "bilibili",
  "media_type": "video",
  "file_path": "D:\\素材库\\B站素材\\3分钟看懂量子纠缠-科普小王-1080P.mp4",
  "file_name": "3分钟看懂量子纠缠-科普小王-1080P.mp4",
  "file_size": 69000000,
  "ext": ".mp4",
  "duration": 183.5,
  "width": 1920,
  "height": 1080,
  "quality": "1080p",
  "cover_path": "D:\\素材库\\封面素材\\1024.jpg",
  "cover_url": "https://i0.hdslb.com/bfs/archive/xxx.jpg",
  "category_id": 2,
  "category_name": "B站视频",
  "tags": [
    { "id": 7, "name": "科普", "color": "#4C8DFF" },
    { "id": 9, "name": "混剪", "color": "#FF9800" }
  ],
  "notes": "用于第 3 期科普混剪开场",
  "source_url": "https://www.bilibili.com/video/BV1xx411c7mD",
  "source_id": "BV1xx411c7mD",
  "fingerprint": "a3f1c0d9e8b7a654",
  "status": "ready",
  "is_duplicate": false,
  "duplicate_group_id": null,
  "created_at": "2026-10-03T14:22:31",
  "updated_at": "2026-10-03T14:25:02",
  "downloaded_at": "2026-10-03T14:25:02"
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `status` | enum | `ready` 正常 / `missing` 文件丢失 / `corrupted` 文件损坏 |
| `fingerprint` | string | 去重指纹 = `sha256(文件大小 + 首 4MB + 尾 4MB)[:16]` |
| `is_duplicate` | bool | 是否存在同指纹的其他素材 |
| `ext` | string | 含点扩展名，小写 |

### 4.3 Task 任务

```json
{
  "id": "tsk_7f3a91c2",
  "type": "download",
  "status": "running",
  "progress": 42.7,
  "title": "下载中：3分钟看懂量子纠缠",
  "params": {
    "url": "https://www.bilibili.com/video/BV1xx411c7mD",
    "media_type": "video",
    "quality": "1080p",
    "category_id": 2,
    "tags": ["科普"]
  },
  "result": null,
  "error_code": null,
  "error_message": null,
  "retry_count": 0,
  "max_retries": 2,
  "speed": 3145728,
  "downloaded_bytes": 29491200,
  "total_bytes": 69000000,
  "eta": 12.6,
  "material_id": null,
  "ref_id": 55,
  "parent_task_id": null,
  "celery_id": "0f5c1a2e-...",
  "created_at": "2026-10-03T14:22:31",
  "started_at": "2026-10-03T14:22:33",
  "finished_at": null
}
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 任务 ID，格式 `tsk_` + 8 位十六进制 |
| `progress` | float | 0~100，保留 1 位小数 |
| `speed` | int | 瞬时速度（字节/秒），非下载类任务为 `null` |
| `eta` | float | 预计剩余秒数，未知为 `null` |
| `ref_id` | int | 关联业务记录 ID：下载类为 `download_records.id`，备份类为 `backups.id` |
| `parent_task_id` | string | 合集/批量下载时的父任务 ID，子任务此项非空 |
| `result` | object | 成功后的产出，见下 |

`result` 按类型：

```json
// download / convert / trim / extract_audio / compress / crop_cover
{ "material_ids": [1024], "output_paths": ["D:\\素材库\\...\\out.mp4"], "file_size": 69000000 }

// subtitle
{ "subtitle_path": "D:\\素材库\\字幕\\1024.srt", "language": "zh", "segments": 128, "text_preview": "大家好，今天……" }

// backup
{ "backup_id": 3, "target_path": "D:\\备份\\worktable_20261003_1422.zip", "file_count": 128, "total_size": 5368709120 }

// dedup_scan
{ "group_count": 6, "duplicate_count": 9, "wasted_bytes": 402653184 }

// duration（工具批量统计）
{ "items": [{ "material_id": 1024, "duration": 183.5, "size": 69000000, "resolution": "1920x1080" }] }
```

### 4.4 DownloadRecord 下载记录

```json
{
  "id": 55,
  "task_id": "tsk_7f3a91c2",
  "url": "https://www.bilibili.com/video/BV1xx411c7mD",
  "platform": "bilibili",
  "content_id": "BV1xx411c7mD",
  "title": "3分钟看懂量子纠缠",
  "author": "科普小王",
  "media_type": "video",
  "quality": "1080p",
  "requested_quality": "4k",
  "status": "success",
  "progress": 100.0,
  "file_path": "D:\\素材库\\B站素材\\3分钟看懂量子纠缠-科普小王-1080P.mp4",
  "file_size": 69000000,
  "duration": 183.5,
  "retry_count": 0,
  "error_code": null,
  "error_message": null,
  "material_id": 1024,
  "is_mock": false,
  "created_at": "2026-10-03T14:22:31",
  "finished_at": "2026-10-03T14:23:18"
}
```

> `requested_quality` 为请求值，`quality` 为实际落地值；二者不同说明发生了画质降级。

### 4.5 Category 分类

```json
{
  "id": 2,
  "name": "B站视频",
  "slug": "bilibili-video",
  "parent_id": null,
  "color": "#FB7299",
  "icon": "video-camera",
  "is_system": true,
  "sort_order": 20,
  "material_count": 86,
  "total_count": 86,
  "children": []
}
```

> `material_count` 为直属素材数，`total_count` 含所有子孙分类。

### 4.6 Tag 标签

```json
{ "id": 7, "name": "科普", "color": "#4C8DFF", "use_count": 42, "created_at": "2026-09-01T10:00:00" }
```

### 4.7 内置分类（首次初始化自动创建，`is_system=true`）

| slug | name | 说明 |
|---|---|---|
| `bilibili-video` | B站视频 | 下载的 B站 视频默认归档 |
| `douyin-video` | 抖音视频 | 下载的抖音视频默认归档 |
| `audio` | 音频素材 | 纯音频、分离音轨 |
| `cover` | 封面素材 | 封面图、裁剪图 |
| `personal` | 自用素材 | 本地导入素材默认归档 |
| `output` | 工具产出 | 转换/截取/压缩的成品 |

---

## 五、系统与合规 System

### 5.1 `GET /api/v1/system/health`

服务健康与依赖探测，前端启动时调用，用于提示「模拟模式」与「ffmpeg 缺失」。

响应 `data`：

```json
{
  "status": "ok",
  "version": "1.0.0",
  "uptime": 3600.5,
  "mock_mode": false,
  "dependencies": [
    { "key": "yt_dlp", "name": "yt-dlp", "available": true, "version": "2026.09.20", "path": "D:\\tools\\yt-dlp.exe", "required": false, "hint": "" },
    { "key": "ffmpeg", "name": "ffmpeg", "available": false, "version": null, "path": null, "required": true, "hint": "未检测到 ffmpeg，格式转换/截取/压缩/字幕提取不可用，请在「设置」中配置路径" },
    { "key": "redis", "name": "Redis", "available": true, "version": "7.2.4", "path": null, "required": false, "hint": "" }
  ],
  "task_broker": "celery",
  "db": { "path": "D:\\创作工作台\\data\\worktable.db", "size": 1258291, "alembic_version": "0001_init" }
}
```

| 字段 | 说明 |
|---|---|
| `status` | `ok` 全部必需依赖就绪；`degraded` 存在 `required=true` 且不可用的依赖（如 ffmpeg），前端应提示用户到「设置」配置 |
| `mock_mode` | `true` 表示未检测到 yt-dlp，解析与下载将运行在[模拟模式](#41-parseresult-解析结果) |
| `hint` | 依赖不可用时的中文引导文案，可直接展示给用户 |
| `db.alembic_version` | 当前迁移版本；若数据库由 `create_all` 初始化则为 `null` |

### 5.2 `GET /api/v1/system/version`

响应 `data`：`{ "version": "1.0.0", "build": "20261003", "python": "3.13.11", "platform": "Windows-11" }`

### 5.3 `GET /api/v1/system/check-update`

手动触发版本检测（PRD 3.4-4）。参数：`?force=false`。结果缓存 6 小时。

响应 `data`：

```json
{
  "current_version": "1.0.0",
  "latest_version": "1.1.0",
  "has_update": true,
  "release_notes": "新增字幕提取多语言支持……",
  "download_url": "https://example.com/worktable-1.1.0.zip",
  "published_at": "2026-10-01T09:00:00",
  "checked_at": "2026-10-03T14:00:00"
}
```

检查失败返回 `70002`，不影响主流程。

### 5.4 `GET /api/v1/system/disclaimer`

首次启动必须展示的版权免责声明（PRD 第八章约束 2）。

响应 `data`：

```json
{
  "version": "1.0",
  "title": "使用声明与版权提示",
  "content": "本工具仅面向个人创作者的素材整理与学习研究……",
  "accepted": false,
  "accepted_at": null
}
```

### 5.5 `POST /api/v1/system/disclaimer/accept`

请求体：`{ "version": "1.0", "accepted": true }`

响应 `data`：`{ "accepted": true, "accepted_at": "2026-10-03T14:20:00" }`

---

## 六、链接解析 Parse

### 6.1 `GET /api/v1/parse/platforms`

响应 `data`：

```json
{
  "platforms": [
    { "code": "bilibili", "name": "B站", "icon": "bilibili", "enabled": true, "supported_content_types": ["video", "part", "collection", "user_post"], "url_examples": ["https://www.bilibili.com/video/BV1xx411c7mD", "https://b23.tv/xxxxx"] },
    { "code": "douyin", "name": "抖音", "icon": "douyin", "enabled": true, "supported_content_types": ["video", "user_post"], "url_examples": ["https://v.douyin.com/xxxxx/"] }
  ],
  "media_types": [
    { "code": "video", "name": "视频" },
    { "code": "audio", "name": "纯音频" },
    { "code": "image", "name": "高清封面图" }
  ]
}
```

### 6.2 `POST /api/v1/parse`

解析单条链接（PRD 3.1.1-1）。命中缓存时可达 PRD 5.1-1 的 P95 ≤ 2 秒目标；未命中时后端按 **20 秒总预算**串行尝试「原生接口 → yt-dlp」，各级通道按剩余预算分配超时，预算耗尽抛 `20006`，不再降级成 `is_mock` 假数据。前端单条请求超时 30s；批量 `/parse/batch` 并发上限 3、整体预算 100s，前端超时 120s。降级结果只短缓存 15s，真实结果缓存 300s。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `url` | string | 是 | — | 视频/合集/分P/短链，长度 8~2048。自动识别平台并展开短链（`b23.tv`、`v.douyin.com`） |
| `expand_collection` | bool | 否 | `true` | 合集是否展开全部子项；`false` 时仅返回子项数量与前 20 条 |
| `force_refresh` | bool | 否 | `false` | 忽略 5 分钟解析缓存 |

响应 `data`：[ParseResult](#41-parseresult-解析结果)，并额外附带两个字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `parse_token` | string | **解析凭证**，有效期见 `expires_in`。创建下载时传 `parse_token` 可跳过二次解析（`POST /downloads`） |
| `mock_reason` | string | 仅模拟模式下出现，说明降级原因（如「未安装 yt-dlp」）。真实解析成功时该字段不存在 |

失败示例：

```json
{ "code": 20004, "message": "作品不存在或已被删除", "data": null, "request_id": "..." }
```

### 6.3 `POST /api/v1/parse/batch`

批量解析（PRD 3.1.1-4，P1 能力）。单次最多 **50** 条，超出返回 `10001`。

请求体：

```json
{ "urls": ["https://v.douyin.com/aaa/", "https://www.bilibili.com/video/BV1xx411c7mD"], "expand_collection": false }
```

响应 `data`：

```json
{
  "total": 2,
  "success_count": 1,
  "failed_count": 1,
  "items": [
    { "url": "https://v.douyin.com/aaa/", "success": true, "result": { "platform": "douyin", "title": "…" }, "error": null },
    { "url": "https://www.bilibili.com/video/BV000", "success": false, "result": null, "error": { "code": 20004, "message": "作品不存在或已被删除" } }
  ]
}
```

> 批量接口**不因单条失败而整体失败**，逐条返回结果。

---

## 七、下载 Downloads

### 7.1 `POST /api/v1/downloads`

创建下载任务（PRD 3.1，P0）。请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `url` | string | 条件必填 | — | 与 `parse_token` 二选一；直接给 URL 时服务端内部先解析 |
| `parse_token` | string | 条件必填 | — | 来自 `POST /parse` 的凭证，可省去重复解析（复用 `ParseResult.expires_in`） |
| `media_type` | enum | 否 | `video` | `video` / `audio` / `image` |
| `quality` | enum | 否 | `original` | 见 [QualityCode](#23-qualitycode-清晰度) |
| `category_id` | int | 否 | 按平台自动归档 | 目标分类，`null` 时按 `storage.organize_by_platform` 自动选择 |
| `tags` | string[] | 否 | `[]` | 入库时自动绑定标签，标签不存在则自动创建 |
| `save_dir` | string | 否 | 设置中的下载目录 | 自定义保存目录（绝对路径） |
| `naming_template` | string | 否 | 设置中的命名模板 | 见 [附录](#附录设置项字典)，如 `{title}-{author}-{quality}` |
| `collection` | object | 否 | `null` | 合集/分P 选择，见下 |
| `auto_add_to_library` | bool | 否 | `true` | 下载完成后是否自动入库 |

`collection` 对象：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `all` | bool | `true` | `true` 下载全部子项；`false` 时按 `indexes` 下载 |
| `indexes` | int[] | `[]` | 要下载的子项序号（1 起），`all=false` 时生效 |

请求示例：

```json
{
  "url": "https://www.bilibili.com/video/BV1xx411c7mD",
  "media_type": "video",
  "quality": "1080p",
  "category_id": 2,
  "tags": ["科普", "混剪"],
  "naming_template": "{title}-{author}-{quality}"
}
```

响应 `data`（HTTP 202）：

```json
{
  "task_ids": ["tsk_7f3a91c2"],
  "tasks": [
    { "id": "tsk_7f3a91c2", "type": "download", "status": "queued", "title": "下载：3分钟看懂量子纠缠", "ref_id": 55 }
  ],
  "total": 1,
  "queue_position": 1
}
```

合集下载时 `task_ids` 含 **1 个父任务 + N 个子任务**（父任务仅做进度聚合，`result.material_ids` 汇聚全部子任务产出）。

错误：`20001` 链接无效、`20002` 平台不支持、`20004` 作品不存在、`30005` 队列已满、`70001` 保存路径不可写。

### 7.2 `POST /api/v1/downloads/batch`

批量创建下载任务（PRD 3.1.1-4，P1）。单次最多 **100** 条。

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `items` | array | 是 | 1~100 条，元素结构见下 |
| `defaults` | object | 否 | 所有 item 的公共默认值，**item 内同名字段优先** |

`items[]` 元素（与 7.1 语义一致）：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `url` | string | 条件必填 | 与 `parse_token` 至少提供一个 |
| `parse_token` | string | 条件必填 | 复用 `POST /parse` 的解析凭证，省去二次解析 |
| `media_type` | enum | 否 | 默认取 `defaults.media_type`，再回落设置项 |
| `quality` | enum | 否 | 同上 |
| `category_id` | int \| null | 否 | 目标分类 |
| `tags` | string[] | 否 | `[]` |
| `save_dir` | string | 否 | 自定义保存目录 |
| `naming_template` | string | 否 | 命名模板，与该 item 单条下载时行为完全一致 |
| `collection` | object | 否 | 合集/分P 选择（`{all, indexes}`），未传时下载全部分集 |

`defaults` 支持字段：`media_type`、`quality`、`category_id`、`auto_add_to_library`、`save_dir`、`naming_template`。

请求示例：

```json
{
  "items": [
    { "parse_token": "b1f0...", "quality": "1080p", "tags": ["风景"] },
    {
      "url": "https://www.bilibili.com/video/BV1xx411c7mD",
      "media_type": "audio",
      "quality": "audio_only",
      "collection": { "all": false, "indexes": [1, 2, 3] }
    }
  ],
  "defaults": {
    "media_type": "video",
    "quality": "original",
    "category_id": null,
    "auto_add_to_library": true,
    "naming_template": "{date}_{title}_{author}"
  }
}
```

响应 `data`：`{ "task_ids": [...], "tasks": [...], "total": 2, "queue_position": 1 }`

> 单条链接时建议直接使用 7.1；批量接口在合集逐个展开后，`total` 为所有子任务与父任务之和。

### 7.3 `GET /api/v1/downloads`

下载记录列表（PRD 3.1.2-3）。查询参数：

| 参数 | 类型 | 说明 |
|---|---|---|
| `page` / `page_size` | int | 分页 |
| `status` | enum | 可重复传参，如 `?status=success&status=failed` |
| `platform` | enum | 平台筛选 |
| `media_type` | enum | 类型筛选 |
| `keyword` | string | 标题/作者/链接模糊匹配 |
| `start_date` / `end_date` | date | 下载时间范围 |
| `sort_by` | string | `created_at`（默认）/ `finished_at` / `file_size` / `title` |
| `order` | string | `desc`（默认）/ `asc` |

响应 `data`：分页对象，`items` 元素为 [DownloadRecord](#44-downloadrecord-下载记录)。

### 7.4 `GET /api/v1/downloads/{id}`

响应 `data`：单个 [DownloadRecord](#44-downloadrecord-下载记录)。

错误：`10002`。

### 7.5 `POST /api/v1/downloads/{id}/retry`

重新下载（PRD 3.1.2-4）。复用原参数，`retry_count` 归零。

响应 `data`：`{ "task_id": "tsk_a1b2c3d4", "status": "queued" }`

错误：`10002` 记录不存在、`30004` 任务仍在运行中、`20004` 原链接已失效。

### 7.6 `POST /api/v1/downloads/{id}/open-folder`

在系统文件管理器中定位文件（打开并选中）。PRD 3.2.2-2。

响应 `data`：`{ "opened": true, "path": "D:\\素材库\\B站素材\\xxx.mp4" }`

错误：`40002` 文件已丢失。

> 服务端仅做本地文件管理器调用，纯本地运行不上报任何路径信息（PRD 5.2-1）。

### 7.7 `POST /api/v1/downloads/{id}/add-to-library`

下载成功但未入库时手动补录素材库。

响应 `data`：`{ "material_id": 1024 }`

### 7.8 `DELETE /api/v1/downloads/{id}`

删除记录。查询参数 `delete_file`（bool，默认 `false`）：`true` 时**同时删除本地文件**（需前端二次确认）。

响应 `data`：`{ "deleted": true, "file_deleted": true }`

### 7.9 `DELETE /api/v1/downloads`

批量删除记录。请求体：`{ "ids": [1,2,3], "delete_file": false }`，最多 500 条。

响应 `data`：`{ "deleted_count": 3, "file_deleted_count": 0 }`

### 7.10 `GET /api/v1/downloads/summary`

响应 `data`：

```json
{
  "total": 328,
  "success": 301,
  "failed": 12,
  "running": 3,
  "canceled": 12,
  "success_rate": 91.8,
  "total_size": 48318382080,
  "by_platform": { "bilibili": 210, "douyin": 118 }
}
```

---

## 八、任务中心 Tasks

### 8.1 `GET /api/v1/tasks`

查询参数：`page`、`page_size`、`type`（可重复）、`status`（可重复）、`ref_id`、`keyword`、`active_only`（bool，默认 `false`，仅返回 `pending/queued/running/paused`）。

响应 `data`：分页对象，`items` 元素为 [Task](#43-task-任务)。

### 8.2 `GET /api/v1/tasks/{id}`

响应 `data`：单个 [Task](#43-task-任务)。错误：`10002`。

### 8.3 任务控制

| 接口 | 方法 | 语义 | 成功响应 `data` |
|---|---|---|---|
| `/api/v1/tasks/{id}/pause` | POST | 暂停执行中的任务；已下载的分片保留 | `{ "id": "...", "status": "paused" }` |
| `/api/v1/tasks/{id}/resume` | POST | 继续已暂停任务，重新入队 | `{ "id": "...", "status": "queued" }` |
| `/api/v1/tasks/{id}/cancel` | POST | 取消任务，清理临时文件 | `{ "id": "...", "status": "canceled" }` |
| `/api/v1/tasks/{id}/retry` | POST | 重试失败/已完成任务，`retry_count` 归零 | `{ "id": "...", "status": "queued" }` |

所有控制接口对状态非法的情况返回 `30004`。

### 8.4 `DELETE /api/v1/tasks/{id}`

删除任务记录，查询参数 `delete_file`（bool，默认 `false`）。响应 `data`：`{ "deleted": true }`

### 8.5 `POST /api/v1/tasks/clear-finished`

清理终态任务记录（PRD 3.4-3 数据清理）。请求体：`{ "statuses": ["success", "canceled"], "older_than_days": 30 }`（`older_than_days` 为空表示不限时间）。

响应 `data`：`{ "deleted_count": 87 }`

### 8.6 `GET /api/v1/tasks/summary`

响应 `data`：

```json
{ "pending": 0, "queued": 3, "running": 2, "paused": 1, "success": 301, "failed": 12, "canceled": 5, "active": 6, "max_concurrent": 3 }
```

### 8.7 WebSocket `/api/v1/ws/tasks`

实时进度推送，详见[第十七章](#十七websocket-实时推送)。

---

## 九、素材库 Materials

### 9.1 `GET /api/v1/materials`

素材列表与检索（PRD 3.2.1-4）。查询参数：

| 参数 | 类型 | 说明 |
|---|---|---|
| `page` / `page_size` | int | 分页，`page_size` 最大 200 |
| `keyword` | string | 标题 / 作者 / 备注 / 标签名 模糊匹配 |
| `category_id` | int | 分类筛选 |
| `include_subcategory` | bool | 默认 `true`，是否含子孙分类素材 |
| `tag_ids` | int[] | 可重复，多标签为 **AND** 关系：`?tag_ids=7&tag_ids=9` |
| `tag_names` | string[] | 按标签名筛选（与 `tag_ids` 互斥，优先 `tag_ids`） |
| `media_type` | enum | 可重复 |
| `platform` | enum | 可重复 |
| `author` | string | 作者精确匹配 |
| `quality` | enum | 清晰度筛选 |
| `start_date` / `end_date` | date | 入库时间范围 |
| `min_duration` / `max_duration` | float | 时长区间（秒） |
| `status` | enum | `ready` / `missing` / `corrupted` |
| `only_duplicate` | bool | 默认 `false`，仅返回存在重复的素材 |
| `sort_by` | string | `created_at`（默认）/ `title` / `file_size` / `duration` / `downloaded_at` |
| `order` | string | `desc`（默认）/ `asc` |

响应 `data`：分页对象，`items` 元素为 [Material](#42-material-素材)。附带 `facets`：

```json
{
  "items": [],
  "total": 1024,
  "page": 1,
  "page_size": 20,
  "pages": 52,
  "facets": {
    "platforms": [{ "value": "bilibili", "count": 610 }, { "value": "douyin", "count": 414 }],
    "media_types": [{ "value": "video", "count": 880 }, { "value": "audio", "count": 120 }, { "value": "image", "count": 24 }],
    "total_size": 48318382080
  }
}
```

> 性能要求：万级素材下检索 ≤ 500ms（PRD 5.1-2），依赖 `title`、`author`、`created_at`、`category_id`、`fingerprint`、`media_type` 索引。

### 9.2 `GET /api/v1/materials/{id}`

响应 `data`：单个 [Material](#42-material-素材)。错误：`40001`。

### 9.3 `PATCH /api/v1/materials/{id}`

局部更新，仅传需要改的字段。

| 字段 | 类型 | 说明 |
|---|---|---|
| `title` | string | 1~200 字符 |
| `author` | string | 1~100 |
| `category_id` | int \| null | 移动分类 |
| `notes` | string | 备注，最长 2000（PRD 3.2.2-3） |
| `tag_ids` | int[] | **全量覆盖**标签集合 |
| `tags` | string[] | 按名称全量覆盖，不存在的自动创建 |

响应 `data`：更新后的 [Material](#42-material-素材)。

### 9.4 `DELETE /api/v1/materials/{id}`

查询参数 `delete_file`（bool，默认 `false`）。响应 `data`：`{ "deleted": true, "file_deleted": false }`

### 9.5 `POST /api/v1/materials/batch`

批量操作（PRD 4.2-2 拖拽移动、批量打标）。

请求体：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `ids` | int[] | 是 | 1~500 条素材 ID |
| `action` | enum | 是 | `add_tags` / `remove_tags` / `move_category` / `delete` |
| `tag_ids` | int[] | 否 | `add_tags`/`remove_tags` 时必填 |
| `category_id` | int \| null | 否 | `move_category` 时必填（`null` 表示移出分类） |
| `delete_file` | bool | 否 | `delete` 时是否删文件，默认 `false` |

响应 `data`：`{ "affected": 12, "failed": [{ "id": 99, "reason": "素材不存在" }] }`

### 9.6 `POST /api/v1/materials/import`

导入本地已有素材（PRD 3.2.1-1）。请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `paths` | string[] | 是 | — | 文件或目录绝对路径，最多 200 条 |
| `recursive` | bool | 否 | `true` | 目录是否递归扫描 |
| `mode` | enum | 否 | `copy` | `copy` / `move` / `reference` |
| `category_id` | int | 否 | `personal` 分类 | 目标分类 |
| `tags` | string[] | 否 | `[]` | 统一附加标签 |
| `skip_duplicate` | bool | 否 | `true` | 命中同指纹素材时跳过 |

响应 `data`（异步返回任务）：

```json
{
  "task_ids": ["tsk_imp01a2"],
  "scanned": 0,
  "message": "已提交后台导入任务，进度请订阅 ws/tasks"
}
```

> 导入过程需读取媒体元数据与指纹，耗时较长，统一走后台任务。`reference` 模式下素材文件保留在原位置，`file_path` 指向原路径。

### 9.7 `POST /api/v1/materials/scan-dir`

导入前预扫描，返回可导入项预览（不写库）。

请求体：`{ "path": "D:\\旧素材", "recursive": true }`

响应 `data`：

```json
{
  "path": "D:\\旧素材",
  "total_files": 128,
  "supported": 120,
  "unsupported": 8,
  "total_size": 10737418240,
  "duplicated": 3,
  "items": [
    { "path": "D:\\旧素材\\a.mp4", "name": "a.mp4", "size": 10485760, "ext": ".mp4", "media_type": "video", "supported": true, "is_duplicate": false, "duration": 62.4 }
  ]
}
```

> `items` 最多返回 500 条，超出时 `truncated: true`。

### 9.8 `GET /api/v1/materials/{id}/stream`

在线预览（PRD 3.2.1-5）。支持 **HTTP Range** 分段请求，供 `<video>` / `<audio>` 标签直接使用。

| 项 | 说明 |
|---|---|
| 请求头 | `Range: bytes=0-1048575`（可选） |
| 响应 | `200` 或 `206 Partial Content`；`Content-Type` 按扩展名推断；`Accept-Ranges: bytes`；`Content-Length`；`Content-Range` |
| 查询参数 | `?download=true` 时附加 `Content-Disposition: attachment` |
| 错误 | 文件丢失返回 `404` + `40002` JSON（前端需处理非 JSON 混用场景） |

图片素材直接返回原图。

### 9.9 `GET /api/v1/materials/{id}/thumbnail`

返回缩略图（图片素材返回原图；视频优先返回已缓存的封面，无封面时实时抽帧）。查询参数：`w`（默认 320）、`h`（默认 180）。

响应：`image/jpeg` 二进制流。生成失败且无可用封面时返回 **默认占位图**（200，非错误）。

### 9.10 素材快捷复用（PRD 3.2.2-2）

| 接口 | 方法 | 说明 | 响应 `data` |
|---|---|---|---|
| `/api/v1/materials/{id}/path` | GET | 获取绝对路径 | `{ "id": 1024, "file_path": "...", "exists": true, "size": 69000000 }` |
| `/api/v1/materials/{id}/open-folder` | POST | 打开所在文件夹并选中文件 | `{ "opened": true, "path": "..." }` |
| `/api/v1/materials/{id}/copy-path` | POST | 复制路径到系统剪贴板 | `{ "copied": true, "path": "..." }` |
| `/api/v1/materials/{id}/export-to-editor` | POST | 导入剪辑软件 | `{ "target": "jianying", "draft_path": "C:\\...\\draft_content.json", "imported": true }` |

`export-to-editor` 请求体：`{ "target": "premiere" | "jianying", "draft_name": "可选草稿名" }`

> 剪映：写入草稿目录 `draft_content.json` 并登记到 `root_meta_info.json`；Premiere：生成 `.prproj` 无法可靠生成时，降级为**在指定项目文件夹内创建素材软链/复制**并返回 `"fallback": true` 说明。目标软件草稿目录不存在时返回 `40005`。

### 9.11 `GET /api/v1/materials/authors`

用于筛选下拉。查询参数 `keyword`、`limit`（默认 50）。

响应 `data`：`{ "items": [{ "name": "科普小王", "count": 42 }] }`

### 9.12 `GET /api/v1/materials/stats`

响应 `data`：

```json
{
  "total": 1024,
  "total_size": 48318382080,
  "total_duration": 186420.5,
  "by_media_type": { "video": 880, "audio": 120, "image": 24 },
  "by_platform": { "bilibili": 610, "douyin": 414 },
  "by_quality": { "1080p": 700, "720p": 180, "4k": 60, "original": 84 },
  "duplicate_count": 9,
  "duplicate_wasted_bytes": 402653184,
  "missing_count": 2,
  "top_tags": [{ "id": 7, "name": "科普", "count": 42 }]
}
```

### 9.13 `POST /api/v1/materials/verify`

校验素材文件是否仍存在（PRD 3.4-3 数据清理）。请求体：`{ "ids": [] }`（空表示全量）。响应 `data`：`{ "checked": 1024, "missing": [{ "id": 99, "file_path": "..." }], "marked": 2 }`，并将 `status` 更新为 `missing`。

---

## 十、查重 Dedup

### 10.1 `POST /api/v1/materials/duplicates/scan`

触发重复检测（PRD 3.2.1-6），异步任务，指纹比对不读全文件。

请求体：`{ "scope": "all" | "category" | "ids", "category_id": null, "ids": [] }`

响应 `data`：`{ "task_id": "tsk_ded01", "status": "queued" }`；完成后 `result` 为 `{ "group_count": 6, "duplicate_count": 9, "wasted_bytes": 402653184 }`。

### 10.2 `GET /api/v1/materials/duplicates`

查询参数：`page`、`page_size`、`strategy`（用于标记推荐保留项）。

响应 `data`：

```json
{
  "items": [
    {
      "group_id": "dgrp_a1b2c3",
      "fingerprint": "a3f1c0d9e8b7a654",
      "count": 3,
      "wasted_bytes": 138000000,
      "recommended_keep_id": 1024,
      "materials": [
        { "id": 1024, "title": "3分钟看懂量子纠缠", "file_path": "...", "file_size": 69000000, "width": 1920, "height": 1080, "quality": "1080p", "created_at": "2026-10-03T14:25:02", "recommended_keep": true },
        { "id": 1031, "title": "3分钟看懂量子纠缠", "file_path": "...", "file_size": 69000000, "width": 1280, "height": 720, "quality": "720p", "created_at": "2026-10-02T09:10:00", "recommended_keep": false }
      ]
    }
  ],
  "total": 6,
  "page": 1,
  "page_size": 20,
  "pages": 1,
  "total_wasted_bytes": 402653184
}
```

### 10.3 `POST /api/v1/materials/duplicates/merge`

手动合并（PRD 3.2.1-6 提醒合并/删除）。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `keep_id` | int | 是 | — | 保留的素材 |
| `remove_ids` | int[] | 是 | — | 要移除的重复素材 |
| `delete_files` | bool | 否 | `false` | 是否同时删除物理文件 |
| `merge_tags` | bool | 否 | `true` | 是否将被删素材的标签/备注合并到保留项 |

响应 `data`：`{ "kept_id": 1024, "removed_count": 2, "freed_bytes": 138000000, "merged_tags": ["风景", "科普"] }`

### 10.4 `POST /api/v1/materials/dedup/clean`

一键清理（PRD 3.2.1-6、3.4-3）。**默认 `dry_run=true` 仅预演**。

请求体：`{ "strategy": "keep_highest_quality", "scope": "all", "category_id": null, "delete_files": true, "dry_run": true }`

响应 `data`：

```json
{
  "dry_run": true,
  "group_count": 6,
  "will_remove": 9,
  "will_free_bytes": 402653184,
  "items": [{ "keep_id": 1024, "remove_ids": [1031, 1042], "freed_bytes": 138000000 }]
}
```

---

## 十一、分类 Categories

### 11.1 `GET /api/v1/categories`

查询参数：`tree`（bool，默认 `true`）、`with_count`（bool，默认 `true`）。

响应 `data`：

```json
{
  "items": [
    {
      "id": 1, "name": "全部素材", "slug": "all", "parent_id": null, "color": "#4C8DFF",
      "is_system": true, "sort_order": 0, "material_count": 1024, "total_count": 1024, "children": []
    },
    {
      "id": 2, "name": "B站视频", "slug": "bilibili-video", "parent_id": null, "color": "#FB7299",
      "is_system": true, "sort_order": 20, "material_count": 86, "total_count": 92,
      "children": [
        { "id": 20, "name": "知识区", "slug": "knowledge", "parent_id": 2, "color": "#4C8DFF", "is_system": false, "sort_order": 10, "material_count": 6, "total_count": 6, "children": [] }
      ]
    }
  ],
  "total": 7
}
```

> `tree=false` 时 `items` 为扁平列表。`全部素材`（`slug=all`）为**虚拟根节点**，不可重命名/删除。

### 11.2 `POST /api/v1/categories`

请求体：`{ "name": "知识区", "parent_id": 2, "color": "#4C8DFF", "icon": "folder", "sort_order": 10 }`

约束：同名同父下不可重复（`10003`）；层级最深 3 级（超出 `10001`）。

响应 `data`：新建的 [Category](#45-category-分类)。HTTP 201。

### 11.3 `GET /api/v1/categories/{id}`

响应 `data`：单个分类。错误：`40003`。

### 11.4 `PUT /api/v1/categories/{id}`

请求体：`{ "name": "...", "parent_id": null, "color": "#...", "icon": "...", "sort_order": 0 }`（全量覆盖）。

> 系统分类允许重命名与排序，但不允许改 `slug` 与 `is_system`；`parent_id` 不可指向自身或子孙（`10001`）。

响应 `data`：更新后的分类。

### 11.5 `DELETE /api/v1/categories/{id}`

查询参数：`move_to`（int \| null，默认 `null`）。

- 分类下无素材时直接删除；
- 有素材且未指定 `move_to`：素材自动移至 `自用素材`，返回 `moved_count`；
- `move_to` 指定非法或指向自身子孙时返回 `10001`；
- 虚拟根 `全部素材` 不可删除（`10003`）。

响应 `data`：`{ "deleted": true, "moved_count": 12, "deleted_children": 2 }`

### 11.6 `POST /api/v1/categories/reorder`

拖拽排序（PRD 4.2-2）。

请求体：`{ "items": [{ "id": 20, "parent_id": 2, "sort_order": 0 }, { "id": 21, "parent_id": 2, "sort_order": 10 }] }`

响应 `data`：`{ "updated": 2 }`

---

## 十二、标签 Tags

### 12.1 `GET /api/v1/tags`

查询参数：`keyword`、`sort`（`usage` 默认 / `name` / `created_at`）、`page`、`page_size`。

响应 `data`：分页对象，`items` 元素为 [Tag](#46-tag-标签)。

### 12.2 `GET /api/v1/tags/hot`

查询参数 `limit`（默认 20，最大 100）。响应 `data`：`{ "items": [{ "id": 7, "name": "科普", "color": "#4C8DFF", "use_count": 42 }] }`

### 12.3 `POST /api/v1/tags`

请求体：`{ "name": "转场", "color": "#FF9800" }`

约束：名称唯一（不区分大小写，`40004`）；长度 1~20。

响应 `data`：新建 Tag，HTTP 201。

### 12.4 `PUT /api/v1/tags/{id}`

请求体：`{ "name": "...", "color": "..." }`。响应 `data`：更新后的 Tag。

### 12.5 `DELETE /api/v1/tags/{id}`

响应 `data`：`{ "deleted": true, "unbound_count": 42 }`

### 12.6 `POST /api/v1/tags/merge`

标签合并。请求体：`{ "source_ids": [7, 9], "target_id": 12 }`。响应 `data`：`{ "merged": 2, "moved_bindings": 18, "target_id": 12 }`

---

## 十三、创作工具 Tools

### 13.1 `GET /api/v1/tools`

工具卡片清单（PRD 4.2-3），含可用性探测。

响应 `data`：

```json
{
  "ffmpeg_available": false,
  "tools": [
    {
      "key": "convert", "name": "格式转换", "description": "视频转 MP4、音频转 MP3，支持批量",
      "icon": "swap", "group": "media", "available": true, "requires": [], "missing_deps": [],
      "endpoint": "/api/v1/tools/convert"
    },
    {
      "key": "trim", "name": "片段截取", "description": "精准截取视频/音频片段，自定义起止时间",
      "icon": "scissors", "group": "media", "available": false, "requires": ["ffmpeg"], "missing_deps": ["ffmpeg"],
      "endpoint": "/api/v1/tools/trim"
    }
  ]
}
```

> `available=false` 时前端置灰并展示 `missing_deps` 提示，引导用户到「设置」配置（错误码 `50001`）。

### 13.2 `POST /api/v1/tools/convert`

格式转换（PRD 3.3-1，P0）。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~50 条 |
| `container` | string | 是 | — | `mp4` / `mkv` / `mov` / `mp3` / `wav` / `m4a` / `gif` |
| `video_codec` | string | 否 | `copy` | `copy`（不重编码，最快）/ `h264` / `h265` / `vp9` |
| `audio_codec` | string | 否 | `aac` | `copy` / `aac` / `mp3` / `opus` |
| `crf` | int | 否 | `23` | 0~51，越小画质越好 |
| `preset` | string | 否 | `medium` | `ultrafast`…`veryslow` |
| `resolution` | string | 否 | `null` | `1920x1080` / `1080p` / `720p`，`null` 表示保持原分辨率 |
| `audio_bitrate` | string | 否 | `192k` | `128k` / `192k` / `320k` |
| `output_dir` | string | 否 | 设置中的工具输出目录 | 绝对路径 |
| `add_to_library` | bool | 否 | `true` | 产出是否自动入库到「工具产出」分类 |

响应 `data`：`{ "task_ids": ["tsk_cv01", "tsk_cv02"], "total": 2, "queue_position": 4 }`

### 13.3 `POST /api/v1/tools/trim`

片段截取（PRD 3.3-1，P1）。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_id` | int | 是 | — | 源素材（视频或音频） |
| `start` | float | 是 | — | 起始秒，≥0 |
| `end` | float | 是 | — | 结束秒，必须 > `start` 且 ≤ 素材时长，否则 `50003` |
| `mode` | enum | 否 | `fast` | `fast` 关键帧对齐秒级完成 / `precise` 重编码精确到帧 |
| `output_format` | string | 否 | 同源 | 输出容器，可顺带转格式 |
| `reencode` | bool | 否 | `false` | 为 `true` 时等价于 `precise` |
| `output_dir` | string | 否 | 设置值 | |
| `add_to_library` | bool | 否 | `true` | |

响应 `data`：`{ "task_id": "tsk_tr01", "status": "queued", "expected_duration": 17.5 }`

### 13.4 `POST /api/v1/tools/extract-audio`

音视频分离（PRD 3.3-1，P0）。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~50 条视频素材 |
| `format` | string | 否 | `mp3` | `mp3` / `wav` / `aac` / `m4a` / `flac` |
| `bitrate` | string | 否 | `192k` | 有损格式生效 |
| `sample_rate` | int | 否 | `44100` | `22050` / `44100` / `48000` |
| `channels` | int | 否 | `2` | `1` 单声道 / `2` 立体声 |
| `output_dir` | string | 否 | 设置值 | |
| `add_to_library` | bool | 否 | `true` | 入库到「音频素材」 |

响应 `data`：`{ "task_ids": ["tsk_ea01"], "total": 1 }`

### 13.5 `POST /api/v1/tools/compress`

画质压缩（PRD 3.3-1），用于适配平台上传规格。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~20 条 |
| `mode` | enum | 否 | `crf` | `crf` / `target_size` |
| `crf` | int | 否 | `26` | `mode=crf` 时生效 |
| `target_size_mb` | float | 否 | `null` | `mode=target_size` 时必填，按目标体积两遍编码 |
| `resolution` | string | 否 | `null` | 可同时降分辨率，如 `1280x720` |
| `preset` | string | 否 | `slow` | |
| `max_bitrate` | string | 否 | `null` | 如 `4M` |
| `output_dir` | string | 否 | 设置值 | |
| `add_to_library` | bool | 否 | `true` | |

响应 `data`：`{ "task_ids": [...], "total": 1 }`。任务 `result` 额外含 `compression_ratio`（压缩率，如 `0.42`）。

### 13.6 `POST /api/v1/tools/duration`

批量时长统计（PRD 3.3-2），**同步接口**（仅读元数据，不重编码，万级素材建议分批每次 ≤ 200）。

请求体：`{ "material_ids": [1024, 1031], "refresh": false }`

响应 `data`：

```json
{
  "total_duration": 366.9,
  "total_size": 138000000,
  "items": [
    { "material_id": 1024, "title": "3分钟看懂量子纠缠", "duration": 183.5, "size": 69000000, "resolution": "1920x1080", "media_type": "video", "ok": true, "error": null },
    { "material_id": 1031, "title": "转场素材", "duration": 183.4, "size": 69000000, "resolution": "1280x720", "media_type": "video", "ok": true, "error": null }
  ]
}
```

> `refresh=true` 时通过 ffprobe 重新读取并回写数据库，否则读库中已有值。

### 13.7 `POST /api/v1/tools/subtitle`

字幕提取（PRD 3.3-2，P1）。需要 ffmpeg + 语音识别后端（`faster-whisper`），缺失时返回 `50001`。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_id` | int | 是 | — | 视频或音频素材 |
| `language` | string | 否 | `zh` | ISO 639-1，简体中文默认 `zh` |
| `model` | string | 否 | `base` | `tiny` / `base` / `small` / `medium`，越大越准越慢 |
| `format` | enum | 否 | `srt` | `srt` / `vtt` / `txt` |
| `translate_to` | string | 否 | `null` | 翻译目标语言，`null` 表示不翻译 |
| `output_dir` | string | 否 | 设置值 | |

响应 `data`：`{ "task_id": "tsk_sb01", "status": "queued", "model": "base", "estimated_seconds": 45 }`

任务 `result` 见 [4.3 Task.result](#43-task-任务)。

### 13.8 `POST /api/v1/tools/crop-cover`

封面裁剪（PRD 3.3-2），适配 B站 16:9 / 抖音 9:16。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_id` | int | 否 | `null` | 视频素材（自动抽帧）或图片来源二选一 |
| `image_path` | string | 否 | `null` | 本地图片绝对路径 |
| `ratio` | string | 否 | `"16:9"` | `16:9` / `9:16` / `1:1` / `4:3` / `custom` |
| `width` | int | 否 | `null` | `ratio=custom` 时必填 |
| `height` | int | 否 | `null` | `ratio=custom` 时必填 |
| `mode` | enum | 否 | `cover` | `cover` / `contain` / `stretch` |
| `anchor` | string | 否 | `center` | 裁剪锚点：`center` / `top` / `bottom` / `left` / `right` / `top-left` 等 |
| `timestamp` | float | 否 | `0` | 视频抽帧时间点（秒） |
| `format` | string | 否 | `jpg` | `jpg` / `png` / `webp` |
| `output_dir` | string | 否 | 设置值 | |
| `add_to_library` | bool | 否 | `true` | 入库到「封面素材」 |

响应 `data`：`{ "task_id": "tsk_cc01", "status": "queued" }`

### 13.9 `GET /api/v1/tools/tasks/{task_id}/output`

获取工具产出信息（部分工具产出不在素材库时使用）。响应 `data`：`{ "task_id": "...", "output_paths": [...], "material_ids": [...], "file_size": 0 }`。错误：`10002`。

### 13.10 `POST /api/v1/tools/upscale`

视频超分辨率（提升分辨率，改善低清素材可用性）。异步任务，返回 `task_ids`。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~20 条，仅支持 `media_type=video` |
| `scale` | float | 否 | `2` | 放大倍数 1~4；填了 `target_resolution` 时忽略 |
| `target_resolution` | string | 否 | `null` | 目标分辨率预设：`480p` / `720p` / `1080p` / `2k` / `1440p` / `4k` / `2160p` |
| `engine` | enum | 否 | `auto` | `auto` / `ffmpeg` / `ai` |
| `model` | string | 否 | 设置项 | AI 模型档位 `fast` / `balanced` / `quality` |
| `sharpen` | bool | 否 | `true` | 放大后 `unsharp` 锐化，减轻插值发虚 |
| `crf` | int | 否 | `18` | 0~51 |
| `preset` | string | 否 | `medium` | x264 preset |
| `output_dir` | string | 否 | 设置值 | |
| `add_to_library` | bool | 否 | `true` | 产出自动入库到「工具产出」分类 |

响应 `data`：`{ "task_ids": ["tsk_..."], "total": 1, "queue_position": 1, "engine": "ffmpeg", "model": "balanced", "estimated_seconds": 11, "expected_duration": "2.0x" }`。

引擎说明：

- `engine=ffmpeg`（以及未配置 AI 程序时的 `auto`）：使用 `scale=...:flags=lanczos` 插值放大，**不生成新细节**，速度快、无额外依赖；
- `engine=ai`：调用「设置 → 创作工具」中配置的外部 AI 程序（如 Real-ESRGAN 的 ncnn-vulkan 版本），命令模板为 `tools.upscale_args`，占位符 `{input}` `{output}` `{scale}` `{model}`；未配置时返回 `50001`。程序**不会自动联网下载**任何模型。

### 13.11 `POST /api/v1/tools/interpolate`

视频补帧（运动补偿插帧提升帧率，用于慢动作更顺滑）。异步任务，返回 `task_ids`。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~20 条，仅支持视频 |
| `mode` | enum | 否 | `multiplier` | `multiplier` 按原帧率倍数 / `target_fps` 指定目标帧率 |
| `multiplier` | float | 否 | `2` | 1~8，`mode=multiplier` 时生效 |
| `target_fps` | float | 否 | `null` | `mode=target_fps` 时必填，>0 且 ≤480 |
| `engine` | enum | 否 | `auto` | `auto` / `ffmpeg` / `ai` |
| `model` | string | 否 | 设置项 | AI 模型档位 |
| `mi_mode` | enum | 否 | `mci` | `mci` 运动补偿 / `blend` 帧混合 / `dup` 复制帧（`dup` 自动改用 `fps` 滤镜，不跑运动估计） |
| `mc_mode` | enum | 否 | `obmc` | `obmc` 更快 / `aobmc` 更准但耗时约翻倍，仅 `mi_mode=mci` 生效 |
| `me_mode` | enum | 否 | `bilat` | `bilat` 更快 / `bidir` 更准但更慢，仅 `mi_mode=mci` 生效 |
| `vsbmc` | bool | 否 | `false` | 可变块运动补偿，更准但明显更慢 |
| `search_param` | int | 否 | `16` | 运动估计搜索精度 4~64，越小越快 |
| `crf` / `preset` / `output_dir` / `add_to_library` | — | 否 | 同 13.10 | |

响应 `data`：`{ "task_ids": ["tsk_..."], "total": 1, "queue_position": 1, "engine": "ffmpeg", "model": "balanced", "estimated_seconds": 610 }`。

> `minterpolate` 为逐帧运动估计，耗时显著高于普通转码：1080P 实测 `mci+obmc+bilat+vsbmc=0` 约 10 倍片长，
> 改用 `aobmc+bidir+vsbmc=1` 约 20 倍，`blend`/`dup` 约 1~2 倍。`estimated_seconds` 会按所选参数估算，
> 建议先用短片段试跑。默认值已按「均衡」档标定（旧默认是最高质量组合，慢一倍）。

> 两个工具均新增任务类型 `upscale` / `interpolate`，产出任务 `result` 结构与其他工具一致（`material_ids` / `output_paths` / `file_size`）。`GET /tools` 的响应新增 `enhance_engines` 字段：`{ "ffmpeg": true, "upscale_ai": false, "interpolate_ai": false }`，用于前端提示走的是 AI 还是 ffmpeg 通道。

### 13.12 `POST /api/v1/tools/anime-denoise`

GPT 二次元图去噪：调用本机 `D:\gpt洗图` 的独立 venv 与原项目 CLI，去除 GPT 生图的鱼鳞纹与碎片化噪点。异步任务，返回 `task_ids`。工作台不安装 torch、不复制模型；运行时由设置项 `tools.anime_denoise_home`（默认 `D:/gpt洗图`）与 `tools.anime_denoise_python`（留空则自动用 `<home>/.venv/Scripts/python.exe`）定位。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `material_ids` | int[] | 是 | — | 1~20 条，仅支持图片素材 |
| `method` | enum | 否 | `esrgan60_l0` | `esrgan60_l0` / `esrgan60` / `cugan60_l0` / `cugan60` / `apisr` / `l0_0.001` / `l0_0.0005` / `all` |
| `l0` | float | 否 | `0.001` | 0~0.05，仅对 `*_l0` 与 `all` 生效；纹理残留调大，腮红/淡阴影被抹平调小 |
| `device` | enum | 否 | `auto` | `auto` 优先 NVIDIA GPU，也支持 `cuda` / `cpu` / `mps` |
| `output_dir` | string | 否 | 设置项 | 留空用「设置 → 工具产出目录」 |
| `add_to_library` | bool | 否 | `true` | 结果登记到「工具产出」分类 |

响应 `data`：`{ "task_ids": ["tsk_..."], "total": 1, "queue_position": 1 }`。

> `method=all` 会生成 7 种候选与一张原尺寸对比图；登记的是对比图，候选 PNG 放在同目录的「<素材名>_去噪候选」子文件夹。输出尺寸与输入一致。外部项目缺失时工具卡片显示不可用，提交返回 `50001`。任务类型 `anime_denoise` 支持暂停/取消与进度上报。

### 13.13 抖音开放 CLI（只读）

抖音开放平台官方 CLI 的本地封装，安装位置由设置项 `tools.douyin_cli_path` 指定（默认 `D:/douyin-open-cli/bin/douyin-open-cli.exe`），配置目录固定为 `D:/douyin-open-cli/config`。当前 CLI 版本为 1.0.12，**仅支持授权与查询，不支持发布/评论等写操作**。前端入口为创作工具卡片 → `/tools/douyin`。

| 方法与路径 | 说明 | 响应 data |
|---|---|---|
| `GET /douyin/capabilities?refresh=false` | 读取本机 CLI 的 `version`/`help` 命令树，判断是否已开放投稿/评论；不登录、不联网，`refresh=true` 跳过 1 小时缓存 | `version`、`groups`、`commands`、`write`、`readonly_only`、`available_extra_groups`、`detected_at` |
| `GET /douyin/status` | 本地登录状态（不联网、不续期） | `logged_in`、`credential_status`、`expires_at` 等 |
| `POST /douyin/login/begin` | 非阻塞发码；`status=pending` 时返回一次性 `qr_token` | `ok`、`status`、`qr_token`、`expires_at` |
| `POST /douyin/login/complete` | 检查一次扫码结果，成功后二维码句柄失效 | `ok`、`status`、`logged_in` |
| `GET /douyin/login/qr/{token}` | 返回本次二维码 PNG（`Cache-Control: no-store`），句柄 10 分钟有效 | 图片流 |
| `POST /douyin/logout` | 删除本地登录态，需用户明确确认后调用 | `{ ok }` |
| `POST /douyin/videos/list` | 查询自己的作品，`count` 1~30，`min_time`/`max_time` 为 Unix 毫秒 | CLI 原始 `data` |
| `POST /douyin/videos/text` | 按 `video_id` 提取口播文案；ID 是 19 位数字，须以**字符串**传入（JS Number 会丢精度） | CLI 原始 `data` |
| `POST /douyin/favorites` | 查询收藏作品，时间参数为 Unix 微秒 | CLI 原始 `data` |

> 接口 `ok=false` 时服务端内容仍在 `data` 中返回，页面据此显示具体原因；不会因超时自动重试写操作。二维码只展示给发起登录的用户，不打印或保存 token。退出授权不会删除已授权期间产生的数据。

> 作品列表、收藏列表的作品 ID 是 19 位整数，后端在返回前统一转为字符串，前端按字符串展示与提交，避免 JS Number 精度丢失导致文案查询失败。`video text` 的 `video_id` 因此是 string 而非 int。

> 能力检测以**实际安装包的 help** 为准，不信任官方 Skill 文档里的超前描述。官方宣传的 `video publish/upload`、`comment create/reply` 在 Windows v1.0.12 的二进制中并不存在（版本接口也只返回 1.0.12），所以 `write` 四项目前均为 `false`。官方更新 CLI 后，页面点「重新检测」即可自动识别，无需改动工作台代码；`write` 任一项变为 `true` 时页面会显示「已开放写能力」。

---

## 十四、备份 Backups

### 14.1 `POST /api/v1/backups`

一键打包备份（PRD 3.2.2-1，P1）。异步任务。

请求体：

| 字段 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `scope` | enum | 是 | — | `all` / `categories` / `materials` |
| `category_ids` | int[] | 否 | `[]` | `scope=categories` 时必填 |
| `material_ids` | int[] | 否 | `[]` | `scope=materials` 时必填 |
| `target_path` | string | 否 | 设置中的备份目录 | 备份输出目录 |
| `format` | enum | 否 | `zip` | `zip` 打包 / `copy` 目录复制 |
| `include_meta` | bool | 否 | `true` | 是否附带 `metadata.json`（素材元数据、标签、分类） |
| `compress_level` | int | 否 | `6` | 0~9，仅 `zip` |
| `skip_duplicate` | bool | 否 | `true` | 目标已存在同名文件时跳过 |

响应 `data`：`{ "task_id": "tsk_bk01", "backup_id": 3, "status": "queued", "estimated_files": 128, "estimated_size": 5368709120 }`

### 14.2 `GET /api/v1/backups`

查询参数：`page`、`page_size`、`status`。响应 `data`：分页对象。

```json
{
  "id": 3, "task_id": "tsk_bk01", "scope": "categories", "format": "zip",
  "category_ids": [2, 3], "target_path": "D:\\备份\\worktable_20261003_1422.zip",
  "file_count": 128, "total_size": 5368709120, "compressed_size": 4831838208,
  "status": "success", "error_message": null, "is_mock": false,
  "created_at": "2026-10-03T14:22:31", "finished_at": "2026-10-03T14:31:02"
}
```

### 14.3 `GET /api/v1/backups/{id}`

响应 `data`：单条备份记录。错误：`10002`。

### 14.4 `POST /api/v1/backups/{id}/open-folder`

响应 `data`：`{ "opened": true, "path": "D:\\备份" }`

### 14.5 `DELETE /api/v1/backups/{id}`

查询参数 `delete_file`（bool，默认 `false`）。响应 `data`：`{ "deleted": true, "file_deleted": false }`

---

## 十五、设置 Settings

### 15.1 `GET /api/v1/settings`

响应 `data`：全部设置项的**当前生效值**（含默认值填充）。键名见[附录](#附录设置项字典)。

```json
{
  "storage.download_dir": "D:\\素材库",
  "storage.organize_by_platform": true,
  "storage.category_subdir": true,
  "download.default_quality": "original",
  "download.default_media_type": "video",
  "download.max_concurrent": 3,
  "download.retry_times": 2,
  "download.naming_template": "{title}-{author}-{quality}",
  "download.auto_add_to_library": true,
  "download.remove_watermark": true,
  "tools.ffmpeg_path": null,
  "tools.yt_dlp_path": null,
  "tools.output_dir": "D:\\素材库\\工具产出",
  "tools.hardware_accel": false,
  "backup.default_target": "D:\\备份",
  "backup.format": "zip",
  "system.theme": "light",
  "system.skin": "aemeath",
  "system.language": "zh-CN",
  "system.auto_check_update": true,
  "system.keep_task_days": 30,
  "compliance.disclaimer_accepted": true,
  "_meta": { "updated_at": "2026-10-03T14:00:00", "customized": ["storage.download_dir"] }
}
```

### 15.2 `PUT /api/v1/settings`

局部更新，仅传要改的键；值为 `null` 表示恢复该键默认值。

请求体：

```json
{
  "storage.download_dir": "E:\\素材库",
  "download.max_concurrent": 5,
  "download.naming_template": "{date}_{title}_{author}"
}
```

校验规则：`download.max_concurrent` 范围 1~10；`download.retry_times` 范围 0~5；未知键返回 `10001`；路径类键会做可写性校验，不可写返回 `70001`。

响应 `data`：更新后的全量设置（同 15.1）。

### 15.3 `POST /api/v1/settings/reset`

请求体：`{ "keys": ["download.max_concurrent"] }`（`keys` 为空表示全部重置）。

响应 `data`：重置后的全量设置。

### 15.4 `POST /api/v1/settings/storage/validate`

校验路径可用性（前端选择目录后即时校验）。

请求体：`{ "path": "E:\\素材库", "create": true }`

响应 `data`：

```json
{ "path": "E:\\素材库", "exists": false, "created": true, "writable": true, "is_dir": true, "free_space": 214748364800, "error": null }
```

### 15.5 `GET /api/v1/settings/storage/stats`

存储占用与构成（PRD 3.4-1）。

响应 `data`：

```json
{
  "download_dir": "D:\\素材库",
  "library_size": 48318382080,
  "library_count": 1024,
  "temp_size": 524288000,
  "cache_size": 104857600,
  "disk": { "path": "D:\\", "total": 512110190592, "used": 402653184000, "free": 109456006592, "usage_percent": 78.6 },
  "by_category": [{ "id": 2, "name": "B站视频", "size": 30064771072, "count": 610 }],
  "by_platform": { "bilibili": 30064771072, "douyin": 18253611008 },
  "by_media_type": { "video": 45097156608, "audio": 2147483648, "image": 1073741824 }
}
```

### 15.6 `POST /api/v1/settings/cleanup`

数据清理（PRD 3.4-3）。**默认 `dry_run=true`**。

请求体：

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `targets` | string[] | `["temp","cache"]` | 可多选：`temp` 临时文件、`cache` 缩略图/解析缓存、`orphan_db` 无物理文件的库记录、`missing_files` 标记丢失素材、`duplicates` 重复素材、`old_tasks` 历史任务记录 |
| `dry_run` | bool | `true` | 预演，仅返回将清理的内容 |

响应 `data`：

```json
{
  "dry_run": true,
  "items": [
    { "target": "temp", "count": 12, "bytes": 524288000, "description": "下载临时分片文件" },
    { "target": "cache", "count": 340, "bytes": 104857600, "description": "缩略图与解析缓存" },
    { "target": "orphan_db", "count": 2, "bytes": 0, "description": "记录存在但文件已删除" }
  ],
  "total_count": 354,
  "total_bytes": 629145600
}
```

### 15.7 `GET /api/v1/settings/naming-preview`

命名模板实时预览（PRD 3.1.2-1）。

查询参数：`template`、`title`、`author`、`quality`、`date`、`platform`、`index`。

响应 `data`：`{ "template": "{title}-{author}-{quality}", "filename": "3分钟看懂量子纠缠-科普小王-1080p.mp4", "valid": true, "unknown_placeholders": [], "illegal_chars_removed": [] }`

---

## 十六、首页统计 Stats

### 16.1 `GET /api/v1/stats/dashboard`

首页总览，一次请求聚合所有卡片数据。

响应 `data`：

```json
{
  "materials": { "total": 1024, "size": 48318382080, "duration": 186420.5, "today_added": 12 },
  "downloads": { "total": 328, "today": 8, "success_rate": 91.8, "failed": 12 },
  "tasks": { "active": 6, "queued": 3, "running": 2, "paused": 1, "failed": 12 },
  "storage": { "library_size": 48318382080, "temp_size": 524288000, "disk_free": 109456006592, "usage_percent": 78.6 },
  "by_platform": [{ "platform": "bilibili", "count": 610, "size": 30064771072 }, { "platform": "douyin", "count": 414, "size": 18253611008 }],
  "by_media_type": [{ "media_type": "video", "count": 880 }, { "media_type": "audio", "count": 120 }, { "media_type": "image", "count": 24 }],
  "recent_tasks": [],
  "recent_materials": [],
  "duplicates": { "group_count": 6, "duplicate_count": 9, "wasted_bytes": 402653184 },
  "missing_count": 2,
  "notices": [
    { "level": "warning", "code": "DEDUP", "message": "检测到 6 组重复素材，可释放 384 MB 空间", "action": "/materials?only_duplicate=true" }
  ]
}
```

`recent_tasks` 为最近 5 条 [Task](#43-task-任务)，`recent_materials` 为最近 8 条 [Material](#42-material-素材)。

### 16.2 `GET /api/v1/stats/trend`

查询参数：`days`（默认 7，范围 1~90）、`metric`（`download` 默认 / `material` / `size`）。

响应 `data`：

```json
{
  "metric": "download",
  "days": 7,
  "items": [
    { "date": "2026-09-27", "download_count": 12, "material_count": 12, "size": 858993459 },
    { "date": "2026-09-28", "download_count": 8, "material_count": 8, "size": 536870912 }
  ],
  "total": 60
}
```

### 16.3 `GET /api/v1/stats/activity`

最近操作动态（下载、转换、删除、备份）。查询参数 `limit`（默认 10，最大 50）。

响应 `data`：`{ "items": [{ "id": 1, "action": "download", "title": "3分钟看懂量子纠缠", "detail": "下载成功 · 1080P · 65.8 MB", "target_type": "material", "target_id": 1024, "created_at": "2026-10-03T14:23:18" }] }`

---

## 十七、WebSocket 实时推送

### 17.1 连接

```
ws://127.0.0.1:8788/api/v1/ws/tasks
```

连接后服务端立即推送一次 `snapshot`（当前活跃任务快照），随后按事件推送增量。

### 17.2 客户端 → 服务端

```json
{ "action": "subscribe", "task_ids": ["tsk_7f3a91c2"], "types": ["download"], "all": false }
{ "action": "unsubscribe", "task_ids": ["tsk_7f3a91c2"] }
{ "action": "ping", "ts": 1760000000 }
```

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `action` | string | — | `subscribe` / `unsubscribe` / `ping` |
| `task_ids` | string[] | `[]` | 指定订阅的任务 |
| `types` | string[] | `[]` | 按任务类型订阅 |
| `all` | bool | `false` | `true` 订阅全部任务事件（任务中心页使用） |

### 17.3 服务端 → 客户端

```json
{ "event": "snapshot", "ts": 1760000000, "data": { "tasks": [] } }

{
  "event": "task.progress",
  "ts": 1760000000,
  "data": {
    "id": "tsk_7f3a91c2", "type": "download", "status": "running",
    "progress": 42.7, "speed": 3145728, "downloaded_bytes": 29491200,
    "total_bytes": 69000000, "eta": 12.6, "title": "下载中：3分钟看懂量子纠缠"
  }
}

{
  "event": "task.finished",
  "ts": 1760000010,
  "data": {
    "id": "tsk_7f3a91c2", "type": "download", "status": "success", "progress": 100.0,
    "material_id": 1024, "ref_id": 55, "result": { "material_ids": [1024], "output_paths": ["..."], "file_size": 69000000 },
    "duration": 47.2
  }
}

{
  "event": "task.failed",
  "ts": 1760000010,
  "data": { "id": "tsk_7f3a91c2", "type": "download", "status": "failed", "error_code": 20004, "error_message": "作品不存在或已被删除", "retry_count": 2 }
}

{ "event": "task.created", "ts": 1760000000, "data": { "id": "tsk_7f3a91c2", "type": "download", "status": "queued", "title": "..." } }
{ "event": "pong", "ts": 1760000000, "data": { "client_ts": 1760000000 } }
```

| event | 触发时机 |
|---|---|
| `snapshot` | 连接建立时 |
| `task.created` | 新任务入队 |
| `task.progress` | 进度变化（节流：最快每 500ms 一条） |
| `task.finished` | 任务成功结束 |
| `task.failed` | 任务失败（含重试耗尽） |
| `task.canceled` | 任务被取消 |
| `pong` | 响应客户端 `ping` |

### 17.4 约束

- 前端断线后按 1s / 2s / 4s / 8s（上限 10s）指数退避重连。
- 服务端空闲 60s 发送心跳 `{"event":"ping"}`；客户端 30s 未收到任何消息应主动重连。
- 单个连接订阅上限 500 个 task_id。

---

## 十八、自定义皮肤素材

素材库就是项目根目录下的 `自定义皮肤/`（与 `音乐/` 同理，实时扫盘、无需导入）。
目录内首次启动会自动生成 `素材规格.md`，列出 12 个槽位的建议尺寸与命名。
用户既可自行按槽位命名丢图，也可通过设置页上传；后端固定文件名为 `<slot><ext>`，
同一槽位只保留一份，覆盖时清掉旧扩展名的文件。

图片经 `/skin-assets/<文件名>` 静态直出（挂载排在 SPA catch-all 之前）。
支持 PNG / WebP / JPG，单张 ≤ 12MB；slot 必须命中白名单，非法扩展名、损坏图片、
路径穿越一律返回 `10001 / 422`。

### 18.1 `GET /api/v1/skin/assets`

实时返回目录路径与已上传素材：

```json
{
  "dir": "D:\\创作工作台\\自定义皮肤",
  "assets": {
    "brand-mark": {
      "name": "brand-mark.png",
      "url": "/skin-assets/brand-mark.png?v=1794380932",
      "size": 35212,
      "mtime": 1794380932,
      "width": 256,
      "height": 256
    }
  }
}
```

`url` 带 mtime 查询串，替换素材后浏览器会主动拉新图。`width/height` 仅供设置页提示
「实际尺寸 ≠ 建议尺寸」，读不到时为 `0`。

### 18.2 `POST /api/v1/skin/upload`

`multipart/form-data`：`slot`（槽位名）+ `file`（图片）。回参与 18.1 相同并附加 `slot`。

槽位白名单（尺寸为建议值，详见 `自定义皮肤/素材规格.md`）：

| slot | 建议尺寸 | 用途 |
|---|---|---|
| `hero-character` | 1280 × 655 | 首页首屏右侧立绘 |
| `hero-rays` | 1400 × 700 | 首屏氛围光带 |
| `panel-frame` | 1600 × 654 | 深色主题首屏外框 |
| `panel-frame-light` | 1600 × 654 | 浅色主题首屏外框（可选） |
| `nav-active` | 296 × 86 | 侧栏选中态 |
| `nav-idle` | 298 × 81 | 侧栏悬停态 |
| `btn-primary` | 261 × 102 | 主按钮底图 |
| `btn-secondary` | 268 × 86 | 次按钮底图 |
| `title-chip` | 295 × 140 | 顶栏标题胶囊 |
| `card-frame` | 277 × 121 | 卡片描边框 |
| `brand-mark` | 256 × 256 | 侧栏品牌角标 / 站点图标 |
| `bgm-icon` | 192 × 159 | 右上角音乐播放器图标 |

### 18.3 `DELETE /api/v1/skin/asset/{slot}`

删除该槽位的图片，回参附加 `removed`（删除数量）。删除后前端自动回落到内置爱弥斯素材。

---

## 附录：设置项字典

| 键 | 类型 | 默认值 | 范围 / 说明 |
|---|---|---|---|
| `storage.download_dir` | string | `{用户文档}\\创作工作台素材` | 素材下载根目录（PRD 3.4-1） |
| `storage.organize_by_platform` | bool | `true` | 按「B站素材/抖音素材」自动分文件夹（PRD 3.1.2-2） |
| `storage.category_subdir` | bool | `true` | 按分类再建子目录 |
| `storage.temp_dir` | string | `{数据目录}\\temp` | 临时分片目录 |
| `download.default_quality` | enum | `original` | 见 QualityCode |
| `download.default_media_type` | enum | `video` | |
| `download.max_concurrent` | int | `3` | 1~10，并发下载数 |
| `download.retry_times` | int | `2` | 0~5，失败自动重试次数（PRD 3.1.2-4） |
| `download.retry_delay` | int | `3` | 秒，重试间隔 |
| `download.timeout` | int | `30` | 秒，单次请求超时 |
| `download.naming_template` | string | `{title}-{author}-{quality}` | 占位符：`{title}` `{author}` `{quality}` `{platform}` `{date}` `{time}` `{index}` `{id}`（PRD 3.1.2-1） |
| `download.auto_add_to_library` | bool | `true` | 下载后自动入库 |
| `download.remove_watermark` | bool | `true` | 优先无水印直链。仅抖音有效（其 `play_addr` 同时给出干净地址与官方分发地址）；B站 的 UP 主水印由投稿时烧录进像素，无第二份文件可选，该开关对其无效 |
| `download.user_agent` | string | `null` | 自定义 UA，`null` 用内置默认 |
| `download.cookie_bilibili` | string | `null` | B站 Cookie（拉取高清晰度所需） |
| `download.cookie_douyin` | string | `null` | 抖音 Cookie |
| `library.default_category_id` | int | `personal` 分类 ID | 导入素材默认分类 |
| `library.auto_scan_on_start` | bool | `false` | 启动时校验素材文件存在性 |
| `tools.ffmpeg_path` | string | `null` | `null` 表示自动探测 PATH |
| `tools.yt_dlp_path` | string | `null` | 同上 |
| `tools.upscale_bin` | string | `null` | 超分外部 AI 程序路径（如 `realesrgan-ncnn-vulkan.exe`），`null` 表示用 ffmpeg 通道 |
| `tools.upscale_args` | string | `-i {input} -o {output} -s {scale} -n {model}` | 外部 AI 程序参数模板，占位符 `{input}` `{output}` `{scale}` `{model}` |
| `tools.interpolate_bin` | string | `null` | 补帧外部 AI 程序路径（如 `rife-ncnn-vulkan.exe`），`null` 表示用 ffmpeg `minterpolate` |
| `tools.interpolate_args` | string | `-i {input} -o {output} -m {model}` | 外部 AI 程序参数模板，占位符 `{input}` `{output}` `{model}` |
| `tools.enhance_model` | string | `balanced` | 画质增强默认模型档位：`fast` / `balanced` / `quality` |
| `tools.output_dir` | string | `{download_dir}\\工具产出` | 工具产出目录 |
| `tools.hardware_accel` | bool | `false` | 启用硬件编解码（NVENC/QSV） |
| `tools.subtitle_model` | string | `base` | 字幕识别模型 |
| `backup.default_target` | string | `{用户文档}\\创作工作台备份` | 备份输出目录 |
| `backup.format` | enum | `zip` | `zip` / `copy` |
| `system.theme` | enum | `light` | `light` / `dark` / `auto` |
| `system.skin` | enum | `aemeath` | `aemeath`（爱弥斯主题）/ `custom`（自定义皮肤）/ `native`（原生简洁界面） |
| `system.language` | string | `zh-CN` | |
| `system.auto_check_update` | bool | `true` | 启动时检查更新（PRD 3.4-4） |
| `system.update_url` | string | 内置地址 | 版本检查地址 |
| `system.keep_task_days` | int | `30` | 任务记录保留天数 |
| `compliance.disclaimer_accepted` | bool | `false` | 免责声明是否已确认 |
| `compliance.disclaimer_version` | string | `null` | 已确认的声明版本 |

### 命名模板占位符

| 占位符 | 说明 | 示例 |
|---|---|---|
| `{title}` | 作品标题（已过滤非法字符 `\/:*?"<>|`） | `3分钟看懂量子纠缠` |
| `{author}` | 作者名 | `科普小王` |
| `{quality}` | 实际清晰度 | `1080p` |
| `{platform}` | 平台中文名 | `B站` |
| `{date}` | 下载日期 | `20261003` |
| `{time}` | 下载时间 | `142231` |
| `{index}` | 合集序号（不足补零） | `03` |
| `{id}` | 内容 ID | `BV1xx411c7mD` |

非法字符自动替换为 `_`，最终文件名超过 200 字符时从 `{title}` 截断并以哈希后缀保证唯一。

---

## 变更记录

| 版本 | 日期 | 说明 |
|---|---|---|
| V1.0 | 2026-10-03 | 首版，覆盖 PRD V1.0 全部 P0/P1 功能与部分 P2 预留 |

---

## 附录 B：实现补充说明（V1.0 实现对齐）

开发过程中对契约的补充与澄清，均以后端实际行为为准：

### B.1 解析

- `POST /parse` 在 `ParseResult` 之外额外返回 `parse_token` 与（模拟模式下的）`mock_reason`，见 [6.2](#62-post-apiv1parse)。
- 解析通道优先级与错误语义见 [4.1](#41-parseresult-解析结果)。
- 解析结果按 `平台 + URL + 是否展开合集` 缓存 **5 分钟**；`parse_token` 有效期 **10 分钟**（`expires_in`）。
- 短链（`b23.tv`、`v.douyin.com`）在解析前自动展开，失败时按原链接继续尝试。
- `items[].extra` 为服务端内部字段（B站 的 `bvid`/`aid`/`cid` 等），供下载阶段直连取流，**前端无需读取**。

### B.2 下载与任务

- 合集/批量下载：选中 **1 个** 分集时**不创建父任务**，`task_ids` 只含该子任务；选中 ≥2 个时 `task_ids` = 1 个父任务 + N 个子任务（**父任务排在数组首位**）。
- 父任务不占用执行器线程：进度由子任务完成情况实时聚合，全部结束时汇总 `material_ids` / `output_paths`；全部失败则父任务失败，全部取消则父任务取消。
- 下载通道优先级与解析一致：B站 优先走原生直链（渐进式 MP4，**不需要 ffmpeg 合流**），失败再降级 yt-dlp。原生通道失败时会**自动 HTTP Range 断点续传**（B站 CDN 会在长连接中途主动断流，实测 51.9MB 的文件在 22MB 处被切断），最多重试 6 次并指数退避，每次重试重新解析直链（CDN 地址带时效签名）。
- 两个通道都失败时，`error_message` 会**同时给出两者的原因**（例如「yt-dlp 412 风控」+「原生通道：连接提前关闭」），便于判断真正的根因。
- **B站 原生通道的兜底识别**：原生通道不再要求解析结果携带 `items[].extra`。当下载参数里没有 `bvid`/`cid`（例如解析降级到了 yt-dlp，或记录由旧版本创建）时，会从 `url` / `content_id` 中正则提取 BV 号、再调 view 接口按 `item_index` 反查 cid，因此**历史记录点「重新下载」也能走原生直连**，不会白白退到 yt-dlp。
- yt-dlp 通道使用 `--retry-sleep fragment:exp=1:3`（片段重试指数退避 1~3 秒）。该选项的合法语法是 `[TYPE:]EXPR`，其中 `EXPR` 必须写成 `exp=START[:END[:BASE]]`；早期版本误写为 `fragment:1:3:exp`，会被 yt-dlp 判为非法表达式并让**所有走 yt-dlp 的下载在参数解析阶段直接失败**。
- 失败自动重试：仅对 `20003 / 20006 / 30001 / 50002` 四类错误重试，次数取设置项 `download.retry_times`（默认 2），重试间隔由 `download.retry_delay` 控制。
- **任务进度每 1.5 秒提交一次数据库**，因此 `GET /tasks` 轮询与 WebSocket 推送都能看到实时进度（只 flush 不 commit 会导致其他连接读到旧值）。
- `DELETE /tasks/{id}` 的 `delete_file` 参数当前仅删除任务记录，不联动删除素材文件（物理文件请通过素材库删除）。
- 模拟模式下下载任务会**成功结束但不产生任何文件**，`result` = `{material_ids: [], output_paths: [], is_mock: true, message: "..."}`，`download_records.is_mock = true`。

### B.3 素材库

- `PATCH /materials/{id}` 为**局部更新**：仅请求体中出现的字段被修改，显式传 `null` 表示清空（如 `category_id: null` 移出分类）。
- `PUT /categories/{id}` 同样为局部更新语义（只更新请求体中出现的键）。
- `POST /materials/batch` 遇到不存在的 ID 不报错，逐条汇总到 `failed[]`。
- `POST /materials/import` 的 `mode=reference` 只登记路径不搬运文件，`file_path` 指向原位置。
- `GET /materials/{id}/thumbnail` 生成失败时返回 **占位 PNG（200）**，不返回错误；视频优先使用已缓存封面，其次 ffmpeg 抽帧，最后尝试拉取 `cover_url`。
- `POST /materials/{id}/export-to-editor`：剪映写入草稿目录与 `root_meta_info.json`；Premiere 无法可靠生成 `.prproj`，降级为在素材同目录创建 `premiere_import/premiere_manifest.txt` 并返回 `fallback: true`。
- 分类的 `material_count` / `total_count` **只统计 `status='ready'` 的素材**；而首页统计、存储统计的库容量统计包含全部记录，`missing_count` 单独给出。

### B.4 备份

- `scope=categories` 会**展开所选分类的全部子孙分类**。
- 备份记录只会统计物理文件存在的素材，因此 `file_count` 可能小于分类内素材总数。
- `format=copy` 时输出目录名为 `worktable_<时间戳>`，按分类名分子目录。

### B.5 工具

- 所有提交型工具接口返回 **HTTP 202**，响应体 `data` 为 `{task_ids, total, queue_position}`；`trim` 额外返回 `expected_duration`，`subtitle` 额外返回 `model`、`estimated_seconds`。
- 依赖缺失时统一返回 `50001` 并在 `message` 中给出缺失的依赖名；`GET /tools` 的 `missing_deps` 与 `available` 始终互为反义。
- `POST /tools/duration` 为**同步接口**（仅读元数据，不重编码）；`refresh=true` 时才调用 ffprobe 重新探测并回写数据库。
- `POST /tools/crop-cover` 支持两种输入：`material_id`（视频自动抽帧）或 `image_path`（本地图片）。仅 `image_path` 时只需 Pillow，不依赖 ffmpeg。
- `mode=target_size` 的压缩采用两遍编码，第一遍输出丢弃到系统空设备。
- 画质增强（13.10 超分 / 13.11 补帧）为**双引擎**：未配置外部 AI 程序时统一走 ffmpeg（`scale=lanczos[+unsharp]` / `minterpolate`），此时 `engine=auto` 会自动降级，只有显式 `engine=ai` 才因缺少程序而返回 `50001`。
- 程序**不会自动联网下载**任何模型或二进制；外部 AI 程序及其参数完全由设置项 `tools.upscale_bin` / `tools.upscale_args` / `tools.interpolate_bin` / `tools.interpolate_args` 决定。
- `GET /tools` 的响应新增 `enhance_engines`（`{ffmpeg, upscale_ai, interpolate_ai}`），前端据此提示当前会走 AI 还是 ffmpeg 通道；该字段为契约扩展，非 API.md 13.1 原文内容。
- 超分 / 补帧在**任务执行阶段**用 ffprobe 重新读取真实帧率与时长，`multiplier` 模式按每个素材自身的帧率计算目标帧率，因此提交时的 `estimated_seconds` 仅为粗略估算。

### B.6 设置与统计

- `GET /downloads/summary` 的 `success_rate = success / (success + failed)`，保留 1 位小数。
- `POST /settings/cleanup` 额外接受可选的 `strategy` 字段（`keep_highest_quality` / `keep_largest` / `keep_earliest`），用于决定 `duplicates` 清理时的保留项；该字段未在 15.6 的请求体中声明，属扩展参数。
- `cleanup` 的 `duplicates` 目标在执行时**只删除数据库记录，不删除物理文件**（避免误删不可恢复），如需删文件请使用 `POST /materials/dedup/clean`。
- `GET /settings/naming-preview` 返回的 `filename` 固定以 `.mp4` 作为后缀，仅用于展示模板效果，实际后缀由素材类型决定。
- 免责声明接受时间记录在内部设置项 `compliance.disclaimer_accepted_at`，不出现在 `GET /settings` 的返回中。
- 额外的非契约端点：`GET /api/v1/system/uptime`（仅返回进程运行时长，未收录进 OpenAPI 文档路径列表）。

### B.7 前端与联调

- 启动时会自动建表并写入内置分类与默认设置（幂等），无需手动执行迁移；需版本化迁移时使用 `alembic upgrade head`。
- 前端构建产物存在时，`GET /` 与未知前端路由均返回 SPA 的 `index.html`；`/api/**` 前缀不会被回退。
- 联调自检：`backend/scripts/verify_api.py`（61 项断言），依赖自检：`backend/scripts/check_deps.py`。
- 模块自检：`backend/scripts/selfcheck.py`，在临时目录内起一个完整应用并逐模块跑通「导入素材 → 工具处理 → 校验产出文件真实落地」全链路，退出码非 0 表示存在失败项；`--full` 会额外实测需要联网下载模型的字幕提取。
