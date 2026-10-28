"""全能模型客户端：Anthropic 原生协议 / OpenAI 兼容协议双通道。

只发一次请求、只取文本，不做流式——Agent 的产出是结构化 JSON，
流式对下游没有价值，反而增加解析复杂度。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.agent.settings import LLMConfig

logger = logging.getLogger(__name__)

# 生成长剧本/分镜时响应可能很慢，读超时给足
_CONNECT_TIMEOUT = 30.0
_READ_TIMEOUT = 300.0

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", re.DOTALL)


def extract_json(text: str) -> Any:
    """从模型回复里抠出 JSON。

    模型经常在 JSON 外面套一段解释或 ```json 代码块，直接 json.loads 会失败。
    这里按「代码块 → 首尾大括号 → 原文」三级回退。
    """
    raw = (text or "").strip()
    if not raw:
        raise AppError(ErrorCode.INTERNAL_ERROR, "模型返回了空内容")

    candidates: list[str] = []
    block = _JSON_BLOCK.search(raw)
    if block:
        candidates.append(block.group(1))
    candidates.append(raw)

    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])
    start, end = raw.find("["), raw.rfind("]")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])

    for candidate in candidates:
        try:
            return json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            continue
    raise AppError(
        ErrorCode.INTERNAL_ERROR,
        "模型返回的不是合法 JSON，请更换模型或降低温度后重试",
        detail=raw[:500],
    )


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class ChatTurn:
    """一次模型回合：要么是文本，要么是若干工具调用，也可能两者都有。"""

    text: str
    tool_calls: list[ToolCall]
    stop_reason: str | None = None


def _parse_arguments(raw: Any) -> dict[str, Any]:
    """工具参数解析：模型偶尔会把 JSON 包成字符串或带尾逗号。"""
    if isinstance(raw, dict):
        return raw
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        return data if isinstance(data, dict) else {"value": data}
    except (json.JSONDecodeError, TypeError):
        logger.warning("工具参数不是合法 JSON：%s", str(raw)[:200])
        return {}


class _LLMHttpError(AppError):
    """带 HTTP 状态码的模型调用异常，供上层决定是否降级重试。"""

    def __init__(self, status: int, message: str, detail: str | None = None) -> None:
        super().__init__(ErrorCode.MEDIA_PROCESS_FAILED, message, detail=detail)
        self.status = status


class LLMClient:
    """统一的大模型文本补全客户端。"""

    def __init__(self, cfg: LLMConfig) -> None:
        self.cfg = cfg

    # ---------- 对外 ----------

    def complete(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool = False,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> str:
        if self.cfg.protocol == "anthropic":
            return self._anthropic(system, user, max_tokens=max_tokens, temperature=temperature)
        return self._openai(
            system, user, json_mode=json_mode, max_tokens=max_tokens, temperature=temperature
        )

    def complete_json(
        self,
        system: str,
        user: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> Any:
        text = self.complete(
            system, user, json_mode=True, max_tokens=max_tokens, temperature=temperature
        )
        return extract_json(text)

    # ---------- 工具调用（对话式 Agent） ----------

    def chat(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str,
        tools: list[dict[str, Any]] | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
    ) -> ChatTurn:
        """带工具的一轮回合。

        `messages` 用中立结构（role=user/assistant/tool），由本方法翻译成
        各家协议，这样上层循环不必关心协议差异。
        """
        if self.cfg.protocol == "anthropic":
            return self._chat_anthropic(
                messages, system=system, tools=tools, max_tokens=max_tokens, temperature=temperature
            )
        return self._chat_openai(
            messages, system=system, tools=tools, max_tokens=max_tokens, temperature=temperature
        )

    def _chat_anthropic(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str,
        tools: list[dict[str, Any]] | None,
        max_tokens: int | None,
        temperature: float | None,
    ) -> ChatTurn:
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "max_tokens": max_tokens or self.cfg.max_tokens,
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "system": system,
            "messages": _to_anthropic_messages(messages),
        }
        if tools:
            body["tools"] = tools
        headers = {
            "x-api-key": self.cfg.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        data = self._post(f"{self.cfg.base_url}/messages", body, headers)

        texts: list[str] = []
        calls: list[ToolCall] = []
        for block in data.get("content") or []:
            if not isinstance(block, dict):
                continue
            kind = block.get("type")
            if kind == "text":
                texts.append(str(block.get("text") or ""))
            elif kind == "tool_use":
                calls.append(
                    ToolCall(
                        id=str(block.get("id") or f"call_{len(calls)}"),
                        name=str(block.get("name") or ""),
                        arguments=_parse_arguments(block.get("input")),
                    )
                )
        return ChatTurn(
            text="\n".join(t for t in texts if t).strip(),
            tool_calls=calls,
            stop_reason=data.get("stop_reason"),
        )

    def _chat_openai(
        self,
        messages: list[dict[str, Any]],
        *,
        system: str,
        tools: list[dict[str, Any]] | None,
        max_tokens: int | None,
        temperature: float | None,
    ) -> ChatTurn:
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": [{"role": "system", "content": system}, *_to_openai_messages(messages)],
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.cfg.max_tokens,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "content-type": "application/json",
        }

        try:
            data = self._post(f"{self.cfg.base_url}/chat/completions", body, headers)
        except _LLMHttpError as exc:
            # 少数兼容端点不支持 tool_choice，去掉再试一次
            if tools and exc.status in {400, 422}:
                body.pop("tool_choice", None)
                data = self._post(f"{self.cfg.base_url}/chat/completions", body, headers)
            else:
                raise

        choices = data.get("choices") or []
        if not choices:
            raise AppError(ErrorCode.INTERNAL_ERROR, "模型未返回任何候选结果")
        choice = choices[0]
        message = choice.get("message") or {}
        calls: list[ToolCall] = []
        for idx, raw in enumerate(message.get("tool_calls") or []):
            fn = raw.get("function") or {}
            calls.append(
                ToolCall(
                    id=str(raw.get("id") or f"call_{idx}"),
                    name=str(fn.get("name") or ""),
                    arguments=_parse_arguments(fn.get("arguments")),
                )
            )
        return ChatTurn(
            text=str(message.get("content") or "").strip(),
            tool_calls=calls,
            stop_reason=choice.get("finish_reason"),
        )

    # ---------- 协议实现 ----------

    def _anthropic(
        self, system: str, user: str, *, max_tokens: int | None, temperature: float | None
    ) -> str:
        url = f"{self.cfg.base_url}/messages"
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "max_tokens": max_tokens or self.cfg.max_tokens,
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        headers = {
            "x-api-key": self.cfg.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        data = self._post(url, body, headers)
        blocks = data.get("content") or []
        parts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
        text = "".join(parts).strip()
        if not text:
            raise AppError(ErrorCode.INTERNAL_ERROR, "模型未返回文本内容")
        return text

    def _openai(
        self,
        system: str,
        user: str,
        *,
        json_mode: bool,
        max_tokens: int | None,
        temperature: float | None,
    ) -> str:
        url = f"{self.cfg.base_url}/chat/completions"
        body: dict[str, Any] = {
            "model": self.cfg.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "max_tokens": max_tokens or self.cfg.max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "content-type": "application/json",
        }

        try:
            data = self._post(url, body, headers)
        except _LLMHttpError as exc:
            # 部分兼容端点（如某些中转站/本地模型）不支持 response_format，
            # 去掉该字段后重试一次，避免因小失大。
            if json_mode and exc.status in {400, 422, 404}:
                body.pop("response_format", None)
                data = self._post(url, body, headers)
            else:
                raise

        choices = data.get("choices") or []
        if not choices:
            raise AppError(ErrorCode.INTERNAL_ERROR, "模型未返回任何候选结果")
        message = choices[0].get("message") or {}
        text = (message.get("content") or "").strip()
        if not text:
            raise AppError(ErrorCode.INTERNAL_ERROR, "模型未返回文本内容")
        return text

    # ---------- HTTP ----------

    def _post(self, url: str, body: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        logger.debug("LLM 请求：%s model=%s", url, body.get("model"))
        try:
            with httpx.Client(timeout=httpx.Timeout(_READ_TIMEOUT, connect=_CONNECT_TIMEOUT)) as client:
                resp = client.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                f"无法连接模型服务：{exc}（请检查 Base URL 与网络）",
            ) from exc

        if resp.status_code >= 400:
            raise _LLMHttpError(
                resp.status_code,
                self._explain(resp.status_code, resp.text),
                detail=resp.text[:500],
            )

        try:
            return resp.json()
        except ValueError as exc:
            raise AppError(
                ErrorCode.INTERNAL_ERROR,
                "模型服务返回的不是 JSON，请检查 Base URL 是否指向 API 根路径（通常以 /v1 结尾）",
                detail=resp.text[:300],
            ) from exc

    @staticmethod
    def _explain(status: int, text: str) -> str:
        snippet = (text or "").strip()[:200]
        if status == 401:
            return "模型鉴权失败（401）：请检查 API Key 是否正确"
        if status == 403:
            return f"模型拒绝访问（403）：{snippet}"
        if status == 404:
            return "接口不存在（404）：请检查 Base URL 是否需要 /v1 后缀，以及模型 ID 是否正确"
        if status == 429:
            return "模型限流（429）：请稍后重试或降低并发"
        if status >= 500:
            return f"模型服务异常（{status}）：{snippet}"
        return f"模型调用失败（{status}）：{snippet}"


# --------------------------------------------------------------------------
# 中立消息 → 各家协议
# --------------------------------------------------------------------------


def _to_anthropic_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Anthropic 要求 tool_result 放在 user 消息的 content 块里，且相邻结果需合并。"""
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        if role == "tool":
            block = {
                "type": "tool_result",
                "tool_use_id": str(msg.get("tool_call_id") or ""),
                "content": str(msg.get("content") or ""),
            }
            prev = out[-1] if out else None
            if (
                prev
                and prev.get("role") == "user"
                and isinstance(prev.get("content"), list)
                and prev["content"]
                and prev["content"][0].get("type") == "tool_result"
            ):
                prev["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
            continue

        if role == "assistant":
            blocks: list[dict[str, Any]] = []
            text = str(msg.get("content") or "").strip()
            if text:
                blocks.append({"type": "text", "text": text})
            for call in msg.get("tool_calls") or []:
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": str(call.get("id") or ""),
                        "name": str(call.get("name") or ""),
                        "input": call.get("arguments") or {},
                    }
                )
            if not blocks:
                blocks.append({"type": "text", "text": "（继续）"})
            out.append({"role": "assistant", "content": blocks})
            continue

        text = str(msg.get("content") or "").strip()
        if not text:
            continue
        out.append({"role": "user", "content": [{"type": "text", "text": text}]})
    return out


def _to_openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.get("role")
        if role == "tool":
            out.append(
                {
                    "role": "tool",
                    "tool_call_id": str(msg.get("tool_call_id") or ""),
                    "content": str(msg.get("content") or ""),
                }
            )
            continue
        if role == "assistant":
            item: dict[str, Any] = {"role": "assistant", "content": str(msg.get("content") or "") or None}
            calls = msg.get("tool_calls") or []
            if calls:
                item["tool_calls"] = [
                    {
                        "id": str(call.get("id") or ""),
                        "type": "function",
                        "function": {
                            "name": str(call.get("name") or ""),
                            "arguments": json.dumps(call.get("arguments") or {}, ensure_ascii=False),
                        },
                    }
                    for call in calls
                ]
            out.append(item)
            continue
        out.append({"role": "user", "content": str(msg.get("content") or "")})
    return out
