# 素材下载

## 支持哪些链接

- **B站**：`https://www.bilibili.com/video/BVxxxx`、`https://b23.tv/xxxx` 短链、番剧 `bangumi/play/epxxxx`、UP 主空间、合集与分P
- **抖音**：`https://www.douyin.com/video/xxxx`、`https://v.douyin.com/xxxx` 短链、图文作品

粘贴整段分享文案也可以，系统会自动从中提取 URL。分享文案里常见的「复制此链接，打开抖音搜索」这类文字不影响识别。

## 画质码

| 码值 | 含义 |
|---|---|
| `original` | 原画质（需要登录权限，B站大会员才能拿 1080P60 / 4K） |
| `4k` | 2160P |
| `1080p` | 1080P |
| `720p` | 720P |
| `480p` | 480P |
| `360p` | 360P |
| `audio_only` | 仅音频 |

B站的高帧率（60fps）只存在于 DASH 流中，程序默认走 DASH 并自动合流音视频。要拿到 1080P60，**必须在设置里配置有效的 B站 Cookie，且账号本身有大会员**。如果拿不到高画质，程序会在任务告警里写明「已降级」以及降级原因。

## 媒体类型

- `video` 视频（含音轨）
- `audio` 音频（提取为 m4a / mp3）
- `image` 封面图

## B站 Cookie 怎么填

打开「设置 → 平台 Cookie」，B站只需三项核心字段：

- `SESSDATA`：登录态，必需
- `bili_jct`：CSRF 校验，部分接口需要
- `buvid3`：设备标识，建议填

也支持直接粘贴浏览器里复制出来的整段 Cookie 字符串，程序会自动拆成字段。抖音对应字段是 `sessionid`、`ttwid`、`msToken`。

Cookie 过期后下载会退回 480P 甚至失败，重新登录复制一次即可。

## 合集与分P

创建下载时可以传 `collection` 参数：

- `{"all": true}` 下载全部
- `{"all": false, "indexes": [1,3]}` 只下载第 1、3 个

不传时按「全部」处理。

## 失败排查顺序

1. 链接是否有效、是否需要登录
2. Cookie 是否过期（B站返回 -101 即未登录）
3. 目标磁盘是否有空间
4. 设置里的下载目录是否可写
5. yt-dlp 兜底通道是否可用（B站原生接口失效时会自动降级）
