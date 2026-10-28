# 设置与常见问题

## 存储

- `storage.download_dir` 下载文件保存位置
- `storage.temp_dir` 临时文件，可以定期清理
- `tools.output_dir` 工具产出位置
- `backup.default_target` 备份目标目录

路径必须存在或可创建。改到机械硬盘会明显影响 ffmpeg 处理速度，建议放 SSD。

## 下载偏好

- `download.default_quality` 默认画质
- `download.default_media_type` 默认媒体类型
- `download.max_concurrent` 同时下载数，1~10。带宽有限时调小反而更快
- `download.auto_add_to_library` 下载后自动入库
- `download.naming_template` 文件命名模板，支持 `{title}` `{author}` `{date}` `{quality}` 等占位符

## 工具与依赖

- `tools.ffmpeg_path` / `tools.yt_dlp_path`：留空自动从 PATH 查找，也可以手动指定可执行文件
- `tools.upscale_bin` / `tools.interpolate_bin`：外部 AI 增强程序，留空则用 ffmpeg 内置滤镜降级
- `tools.subtitle_model_dir`：本地 Whisper 模型目录，配置后完全离线
- `tools.hf_endpoint`：模型下载源，默认国内镜像

## 常见问题

**Q：下载只有 480P / 720P，明明选了原画质**
A：B站高画质需要登录。检查「设置 → 平台 Cookie」里的 `SESSDATA` 是否有效、账号是否有大会员。1080P60 只对大会员开放。

**Q：补帧要跑很久，是不是卡住了**
A：正常。`mci` 模式是逐帧运动估计，1 分钟 1080P 大约 10~20 分钟。看任务详情里的进度是否在涨，涨就说明在跑。想快就用 `dup` 或 `blend`。

**Q：转码/截取任务失败，提示找不到 ffmpeg**
A：设置里 `tools.ffmpeg_path` 没配置且 PATH 里也没有。到「设置 → 工具与依赖」点自动检测，或手动填 ffmpeg.exe 路径。

**Q：素材库里的文件打不开**
A：状态是 `missing`，说明磁盘文件被移动或删除了。可以重新下载，或把文件放回原路径后执行「校验」。

**Q：任务一直排队不动**
A：并发上限在 `download.max_concurrent`，或者前面的任务在跑。等前一个结束，或者取消掉不需要的。

**Q：备份很大很慢**
A：`backup.format` 为 `zip` 会打包，改 `copy` 是直接复制目录，速度更快但占空间。

**Q：能不能让 AI 直接帮我操作**
A：可以。「AI 智能成片 → 助手」支持对话式操作：查素材、建下载任务、跑工具、看进度，都会真实执行。删除类操作不会自动执行，需要你手动确认。
