"""Cookie 归一化工具：把用户粘贴的多种 cookie 形式统一为下游需要的格式。

## 为什么需要它

用户从浏览器导出的 cookie 可能是以下任一形式：

- **Header 字符串**（开发者工具「复制 cookie 值 / 复制为 cURL」）：
  ``SESSDATA=xxx; bili_jct=yyy; ...``
- **Netscape 文本**（Cookie-Editor 插件的 *Netscape* 导出）：
  多行 ``domain\tTRUE\t/\tFALSE\t0\tname\tvalue``，首行 ``# Netscape HTTP Cookie File``
- **JSON 数组 / JSON 对象**（Cookie-Editor 的 *JSON* 导出、``JSON.stringify`` 打印）：
  ``[{"name":"SESSDATA","value":"xxx"}, ...]`` 或 ``{"SESSDATA":"xxx"}``
- **整段被引号包住**：从控制台 ``JSON.stringify(document.cookie)`` 复制会得到
  ``"SESSDATA=xxx; bili_jct=yyy"``——引号会让第一个字段名变成 ``"SESSDATA``，
  B站 认不出这个键，于是等同未登录（这条曾经让一个大会员账号只拿到 720P）。
- **带 ``Cookie:`` 前缀**（cURL 命令里常见）。

B站 原生通道把整段 cookie 直接塞进 ``Cookie:`` 请求头，抖音 Playwright 需要 ``name=value``
字典。若用户粘了 Netscape/JSON 文本却当 Header 用，B站 会当作无效、等同未登录，于是
``playurl`` 降级到限免清晰度（360P/480P）——这是「填了 cookie 却只有低清」的常见原因。

注意：cookie 只影响**能拿到多高的清晰度**，与画面上的水印无关。B站 的
「UP 主昵称 + bilibili」角标由 UP 主投稿时开启、服务端转码时烧进像素，
所有清晰度版本都带，填不填 cookie 都一样。
"""

from __future__ import annotations

import json
import re
from typing import Any

__all__ = ["normalize_cookie_to_header", "normalize_cookie_to_dict"]

#: 合法 cookie 名：字母数字与 ``_ - .``（B站/抖音实际用到的键都落在这个范围内）
_KEY_RE = re.compile(r"^[A-Za-z0-9_\-.]+$")

#: cURL / 文档中常见的 ``Cookie:`` / ``Set-Cookie:`` 前缀
_PREFIX_RE = re.compile(r"^(?:set-cookie|cookie)\s*:\s*", re.IGNORECASE)


def _strip(raw: str | None) -> str:
    if not raw:
        return ""
    return raw.strip()


def _clean_key(key: str) -> str:
    """清洗字段名：去掉引号/大括号/空白等粘贴时常见的脏字符，非法名返回空串。"""
    cleaned = key.strip().strip("\"'{}[]").strip()
    return cleaned if _KEY_RE.match(cleaned) else ""


def _clean_value(value: str) -> str:
    """清洗字段值：只去掉两端的引号与空白，保留内部字符（SESSDATA 含 ``%2C``/``*``）。"""
    return value.strip().strip("\"'").strip()


def _header_from_pairs(pairs: dict[str, str]) -> str:
    return "; ".join(f"{k}={v}" for k, v in pairs.items())


def _pairs_from_dict(obj: dict[str, Any]) -> dict[str, str]:
    """``{"name":..,"value":..}``（单条）或 ``{"SESSDATA": "xxx"}``（映射）两种形态。"""
    name = obj.get("name") or obj.get("Name")
    value = obj.get("value") or obj.get("Value")
    if name is not None and value is not None:
        key = _clean_key(str(name))
        return {key: _clean_value(str(value))} if key else {}

    out: dict[str, str] = {}
    for raw_key, raw_value in obj.items():
        key = _clean_key(str(raw_key))
        if key and not isinstance(raw_value, (dict, list)):
            out[key] = _clean_value(str(raw_value))
    return out


def _strip_quotes(text: str) -> str:
    """只去掉 ``Cookie:`` 前缀与整段成对引号，**不动**方括号/花括号（它们是 JSON 语法）。"""
    t = _PREFIX_RE.sub("", text.strip()).strip()
    for quote in ('"', "'"):
        if len(t) >= 2 and t.startswith(quote) and t.endswith(quote):
            t = t[1:-1].strip()
    return t


def _unwrap(text: str) -> str:
    """去掉外层包装：``Cookie:`` 前缀、成对引号、以及误粘进来的花括号/方括号。

    仅用于**非 JSON** 的 header 风格文本——JSON 必须先被解析，否则 ``[...]`` 的
    外层符号会被当成脏字符剥掉，导致数组/对象整体解析失败。
    """
    t = _strip_quotes(text)
    changed = True
    while changed and len(t) >= 2:
        changed = False
        for opener, closer in (("{", "}"), ("[", "]")):
            if t.startswith(opener) and t.endswith(closer):
                t = t[1:-1].strip()
                changed = True
    return t


def _pairs_from_json(text: str) -> dict[str, str]:
    """尝试把文本当 JSON 解析（数组或对象），失败返回空字典。"""
    if not (text.startswith("[") or text.startswith("{")):
        return {}
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return {}

    pairs: dict[str, str] = {}
    if isinstance(parsed, list):
        for item in parsed:
            if isinstance(item, dict):
                pairs.update(_pairs_from_dict(item))
    elif isinstance(parsed, dict):
        pairs.update(_pairs_from_dict(parsed))
    return pairs


def _pairs_from_header_like(text: str) -> dict[str, str]:
    """按 ``;`` / 换行切分 ``k=v``，逐项清洗键名与值。"""
    pairs: dict[str, str] = {}
    for raw_pair in re.split(r"[;\n\r]+", text):
        pair = raw_pair.strip().strip(",").strip()
        if not pair or "=" not in pair:
            continue
        key, value = pair.split("=", 1)
        clean_key = _clean_key(key)
        if clean_key:
            pairs[clean_key] = _clean_value(value)
    return pairs


def normalize_cookie_to_header(raw: str | None) -> str | None:
    """把任意受支持的 cookie 形式统一为 ``name=value; name=value`` Header 字符串。

    无法解析（空/全是注释/无有效键值对）时返回 ``None``。
    """
    text = _strip(raw)
    if not text:
        return None

    # 1) JSON 优先（数组 / 对象；也可能是被整段引号包住的 JSON）
    for candidate in (text, _strip_quotes(text)):
        pairs = _pairs_from_json(candidate)
        if pairs:
            return _header_from_pairs(pairs)

    text = _unwrap(text)
    if not text:
        return None

    # 2) Netscape 文本：制表符分隔的 7 字段行
    if "# Netscape" in text or "\t" in text:
        pairs = {}
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) >= 7:
                key = _clean_key(parts[5])
                if key:
                    pairs[key] = _clean_value(parts[6])
        if pairs:
            return _header_from_pairs(pairs)

    # 3) 纯 Header 字符串（中文分号先转英文）
    pairs = _pairs_from_header_like(text.replace("；", ";"))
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
