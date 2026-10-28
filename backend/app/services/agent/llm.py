"""全能模型客户端：Anthropic 原生协议 / OpenAI 兼容协议双通道。

只发一次请求、只取文本，不做流式——Agent 的产出是结构化 JSON，
流式对下游没有价值，反而增加解析复杂度。
"""

from __future__ import annotations

import json
import logging
import re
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
