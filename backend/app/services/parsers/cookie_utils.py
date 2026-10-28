"""Cookie 归一化工具：把用户粘贴的多种 cookie 形式统一为下游需要的格式。

## 为什么需要它

用户从浏览器导出的 cookie 可能是以下任一形式：

- **Header 字符串**（开发者工具「复制 cookie 值 / 复制为 cURL」）：
  ``SESSDATA=xxx; bili_jct=yyy; ...``
- **Netscape 文本**（Cookie-Editor 插件的 *Netscape* 导出）：
  多行 ``domain\tTRUE\t/\tFALSE\t0\tname\tvalue``，首行 ``# Netscape HTTP Cookie File``
- **JSON 数组**（Cookie-Editor 插件的 *JSON* 导出）：
  ``[{"name":"SESSDATA","value":"xxx","domain":".bilibili.com",...}, ...]``

B站 原生通道把整段 cookie 直接塞进 ``Cookie:`` 请求头，抖音 Playwright 需要 ``name=value``
字典。若用户粘了 Netscape/JSON 文本却当 Header 用，B站 会当作无效、等同未登录，于是
`playurl` 降级到限免清晰度（360P/480P 带水印补丁）——这正是「填了 cookie 却仍有水印」
的最常见原因。统一归一化后，无论粘哪种格式都能正确生效。
"""

from __future__ import annotations

import json
from typing import Any

__all__ = ["normalize_cookie_to_header", "normalize_cookie_to_dict"]


def _strip(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.strip()


def _header_from_pairs(pairs: dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def normalize_cookie_to_header(raw: str | None) -> str | None:
    """把任意受支持的 cookie 形式统一为 ``name=value; name=value`` Header 字符串。

    无法解析（空/全是注释/无有效键值对）时返回 ``None``。
    """
    text = _strip(raw)
    if not text:
        return None

    # 1) JSON 数组：[{"name":..,"value":..}, ...] 或 [{"Name":..,"Value":..}, ...]
    if text.lstrip().startswith("["):
        try:
            arr = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            arr = None
        if isinstance(arr, list) and arr:
            pairs: dict[str, str] = {}
            for item in arr:
                if not isinstance(item, dict):
                    continue
                name = item.get("name") or item.get("Name")
                value = item.get("value") or item.get("Value")
                if name is not None and value is not None:
                    pairs[str(name)] = str(value)
            if pairs:
                return _header_from_pairs(pairs)

    # 2) Netscape 文本：含制表符分隔的 7 字段行
    if "# Netscape" in text or "\t" in text:
        pairs = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7 and parts[5]:
                pairs[parts[5]] = parts[6]
        if pairs:
            return _header_from_pairs(pairs)

    # 3) 纯 Header 字符串：中文分号 → 英文分号，去空白
    cleaned = text.replace("；", ";")
    pairs = {}
    for pair in cleaned.split(";"):
        pair = pair.strip()
        if "=" in pair:
            key, value = pair.split("=", 1)
            key = key.strip()
            if key:
                pairs[key] = value.strip()
    if pairs:
        return _header_from_pairs(pairs)

    return None


def normalize_cookie_to_dict(raw: str | None) -> dict[str, str]:
    """把任意受支持的 cookie 形式统一为 ``name -> value`` 字典（供 Playwright 等使用）。"""
    header = normalize_cookie_to_header(raw)
    if not header:
        return {}
    out: dict[str, str] = {}
    for pair in header.split(";"):
        pair = pair.strip()
        if "=" in pair:
            key, value = pair.split("=", 1)
            key = key.strip()
            if key:
                out[key] = value.strip()
    return out
