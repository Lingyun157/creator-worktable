# 素材库

## 素材的来源

1. 下载任务成功后自动入库
2. 手动导入本地文件或目录
3. 创作工具产出的文件（转码、截取、补帧等结果，默认也入库）

## 检索参数

`search_materials` 支持的筛选条件：

| 参数 | 说明 |
|---|---|
| `keyword` | 模糊匹配标题、作者、备注、标签名 |
| `platforms` | `bilibili` / `douyin` / `local` |
| `media_types` | `video` / `audio` / `image` |
| `tags` | 标签名列表，多个标签是「同时具备」语义 |
| `category_id` | 分类 ID，默认包含子分类 |
| `min_duration` / `max_duration` | 时长范围（秒） |
| `author` | 作者名精确包含匹配 |
| `only_duplicate` | 只看重复素材 |
| `status` | `normal` / `missing`（文件丢失） |
| `sort_by` | `created_at` / `duration` / `file_size` / `title` |
| `order` | `asc` / `desc` |

分页参数是 `page`（从 1 起）和 `page_size`（最大 100）。

## 分类

内置分类树三档：平台 → 内容类型 → 自定义。默认分类在设置里可以改。移动素材到其他分类用 `POST /materials/batch` 的 `move` 动作。

## 标签

标签是全局共享的，带颜色。给素材加标签时如果标签不存在会自动创建。多个标签检索是 AND 关系。

## 重复检测

判定依据是**文件内容指纹**（不是文件名）：

- `POST /materials/duplicates/scan` 触发扫描任务
- `GET /materials/duplicates` 查看分组结果
- `POST /materials/duplicates/merge` 合并指定分组
- `POST /materials/dedup/clean` 一键清理

合并会保留文件体积最大或码率最高的那条，其余记录被删除（可选删文件）。合并前务必确认，这个操作不可撤销。

## 文件丢失

素材记录在、磁盘文件被手动删掉，`status` 会变成 `missing`。用 `POST /materials/verify` 全量校验可刷新状态。丢失的素材无法预览、无法作为工具输入。

## 预览

`GET /materials/{id}/stream` 支持 HTTP Range，可以直接给 `<video>` 标签用。

## 删除

`DELETE /materials/{id}?delete_file=false` 默认只删记录保留文件。`delete_file=true` 会连磁盘文件一起删，**不可撤销**。
