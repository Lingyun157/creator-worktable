# 创作工具

所有工具都需要 `material_ids` 指向素材库里的记录。工具产出的文件默认入库，可以在参数里用 `add_to_library: false` 关掉。

## 格式转换 convert

把视频/音频转成另一种容器或编码。

- `container`：`mp4` / `mkv` / `mov` / `mp3` / `wav` / `m4a` / `gif`
- `video_codec`：默认 `copy`（不重编码，最快）；要改分辨率或压缩时用 `libx264`
- `crf`：质量，0~51，默认 23，越小越清晰、体积越大
- `resolution`：如 `1920x1080`、`1280x720`
- 转音频容器（mp3/wav/m4a）会自动丢弃视频流

## 片段截取 trim

- `start` / `end`：秒，`end` 必须大于 `start`
- `mode`：`fast` 关键帧对齐（秒级完成，起点可能偏移 1~2 秒）或 `precise` 精确重编码
- 需要画面严格对齐时用 `precise`

## 音频分离 extract-audio

- `format`：`mp3` / `wav` / `m4a` / `aac`
- `bitrate`：默认 `192k`
- `sample_rate`：默认 44100
- `channels`：1 单声道 / 2 立体声

## 画质压缩 compress

两种模式：

- `mode: "crf"` 按质量压缩，`crf` 默认 26。适合「尽量小但可接受」
- `mode: "target_size"` 按目标体积压缩，必须给 `target_size_mb`。程序用两遍编码逼近目标大小

`resolution` 可以同时降分辨率，进一步减小体积。

## 时长统计 duration

同步接口，不产生任务。返回每条素材的时长、体积、分辨率，以及总计。建议一次不超过 200 条。

## 字幕提取 subtitle

- `model`：`tiny` / `base` / `small` / `medium`。越大越准也越慢，中文建议 `small` 起步
- `language`：默认 `zh`
- `format`：`srt` / `vtt` / `txt`
- 首次使用会下载 Whisper 模型（几十到几百 MB），可在设置里配置本地模型目录跳过下载

## 封面裁剪 crop-cover

- 输入二选一：`material_id`（从视频截帧）或 `image_path`（本地图片）
- `ratio`：`16:9`（B站）或 `9:16`（抖音）
- `mode`：`cover` 裁切填满 / `contain` 留边 / `stretch` 拉伸
- `anchor`：`center` / `top` / `bottom` / `left` / `right`
- `timestamp`：从第几秒截帧，默认 0

## 超分辨率 upscale

- `scale`：1~4 倍，或直接用 `target_resolution` 指定 `720p` / `1080p` / `2k` / `4k`
- `model`：`fast` / `balanced` / `quality`
- 配置了 AI 超分程序就走 AI，没配置自动降级 ffmpeg 的 lanczos 插值（速度快但细节一般）

## 补帧 interpolate

把低帧率视频提升到高帧率。

- `target_fps`：目标帧率，常用 60 / 120
- `multiplier`：倍数模式，2 表示翻倍
- `mi_mode`：
  - `mci` 运动补偿插帧，质量最好，**速度很慢**
  - `blend` 帧混合，快但有重影
  - `dup` 复制帧，几乎不耗时，只对齐时间轴，不产生真实中间帧
- `mc_mode`：`obmc` 均衡 / `aobmc` 更准但更慢
- `me_mode`：`bilat` 均衡 / `bidir` 双向更准更慢
- `vsbmc`：可变块运动补偿，开启后明显更慢
- `parallel`：并行进程数，不填自动按 CPU 核数决定

### 补帧的耗时预期

补帧是逐帧运动估计，比普通转码慢一到两个数量级。实测 1080P 30→60 的参考值：

| 参数档位 | 1 分钟素材耗时 |
|---|---|
| `dup` | 约 1 分钟 |
| `blend` | 约 1~2 分钟 |
| `mci` + obmc + bilat（均衡） | 约 10 分钟 |
| `mci` + aobmc + bidir + vsbmc（极致） | 约 20 分钟以上 |

程序会把素材切成多段并行处理，所以核数越多越快。如果只是想让播放器识别成高帧率，用 `dup` 就够了；要真实流畅度才需要 `mci`。

## 产出

工具任务成功后，`GET /tools/tasks/{task_id}/output` 返回：

- `output_paths`：磁盘路径列表
- `material_ids`：入库后的素材 ID，可直接拿去做下一步处理

注意 `output_paths` 里的文件**可能已被移动**，以 `material_ids` 为准更可靠。
