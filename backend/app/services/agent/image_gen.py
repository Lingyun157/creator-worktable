"""图片模型客户端：OpenAI Images 兼容协议。

只支持 `/images/generations` 这一种调用方式——国内主流中转站、DashScope 兼容模式、
SiliconFlow 都实现了它，够用且不需要为每家写适配。
"""

from __future__ import annotations

import base64
import binascii
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import httpx

from app.core.constants import ErrorCode
from app.core.errors import AppError
from app.services.agent.settings import ImageConfig

logger = logging.getLogger(__name__)

_TIMEOUT = httpx.Timeout(300.0, connect=30.0)

# 单个任务最多同时生成几张图，太高容易被限流
_MAX_CONCURRENCY = 3
_RETRIES = 2


class ImageClient:
    """按提示词生成图片并落盘。"""

    def __init__(self, cfg: ImageConfig) -> None:
        self.cfg = cfg

    def generate(self, prompt: str, target: Path, *, retries: int = _RETRIES) -> Path:
        """生成单张图，失败自动重试；成功返回落盘路径。"""
        target.parent.mkdir(parents=True, exist_ok=True)
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                payload = self._request(prompt)
                self._save(payload, target)
                return target
            except AppError as exc:
                last_error = exc
                # 鉴权/参数错误重试无意义，直接抛
                if exc.code == ErrorCode.TOOL_UNAVAILABLE:
                    raise
                logger.warning("图片生成第 %d 次失败：%s", attempt + 1, exc.message)
            except (httpx.HTTPError, OSError, ValueError) as exc:
                last_error = exc
                logger.warning("图片生成第 %d 次异常：%s", attempt + 1, exc)
        raise AppError(
            ErrorCode.MEDIA_PROCESS_FAILED,
            f"图片生成失败：{last_error}",
        )

    def generate_many(
        self,
        jobs: list[tuple[str, Path]],
        *,
        on_done: "callable | None" = None,
    ) -> dict[str, Path]:
        """并发生成多张图。`jobs` 为 (prompt, target_path) 列表。

        单张失败不会中断整批，返回成功的结果；全部失败时抛错。
        """
        results: dict[str, Path] = {}
        errors: list[str] = []
        with ThreadPoolExecutor(max_workers=_MAX_CONCURRENCY, thread_name_prefix="img") as pool:
            futures = {pool.submit(self.generate, prompt, path): (prompt, path) for prompt, path in jobs}
            for fut in as_completed(futures):
                prompt, path = futures[fut]
                try:
                    results[str(path)] = fut.result()
                except AppError as exc:
                    errors.append(exc.message)
                except Exception as exc:  # noqa: BLE001
                    errors.append(str(exc))
                if on_done:
                    on_done(1)
        if not results:
            detail = errors[0] if errors else "未知错误"
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"全部配图失败：{detail}")
        if errors:
            logger.warning("部分配图失败（%d/%d）：%s", len(errors), len(jobs), errors[0])
        return results

    # ---------- 内部 ----------

    def _request(self, prompt: str) -> dict:
        url = f"{self.cfg.base_url}/images/generations"
        body = {
            "model": self.cfg.model,
            "prompt": prompt,
            "n": 1,
            "size": self._normalize_size(self.cfg.size),
        }
        headers = {
            "Authorization": f"Bearer {self.cfg.api_key}",
            "content-type": "application/json",
        }
        logger.debug("图片请求：%s model=%s size=%s", url, body["model"], body["size"])

        try:
            with httpx.Client(timeout=_TIMEOUT) as client:
                resp = client.post(url, json=body, headers=headers)
                if resp.status_code == 400 and "size" in (resp.text or "").lower():
                    # 某些模型只接受固定尺寸，去掉 size 让其用默认值
                    body.pop("size", None)
                    resp = client.post(url, json=body, headers=headers)
        except httpx.HTTPError as exc:
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                f"无法连接图片模型服务：{exc}",
            ) from exc

        if resp.status_code >= 400:
            snippet = (resp.text or "").strip()[:200]
            if resp.status_code == 401:
                msg = "图片模型鉴权失败（401）：请检查 API Key"
            elif resp.status_code == 404:
                msg = "图片接口不存在（404）：请确认 Base URL 是否以 /v1 结尾"
            elif resp.status_code == 429:
                msg = "图片模型限流（429）：请稍后重试"
            else:
                msg = f"图片模型调用失败（{resp.status_code}）：{snippet}"
            if resp.status_code == 401:
                raise AppError(ErrorCode.TOOL_UNAVAILABLE, msg)
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, msg)

        try:
            data = resp.json()
        except ValueError as exc:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "图片接口返回的不是 JSON") from exc

        items = data.get("data") or []
        if not items:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "图片接口未返回结果")
        return items[0]

    def _save(self, item: dict, target: Path) -> None:
        """支持 base64 与 URL 两种返回形式。"""
        b64 = item.get("b64_json")
        if b64:
            try:
                blob = base64.b64decode(b64)
            except (binascii.Error, ValueError) as exc:
                raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "图片 base64 解码失败") from exc
            target.write_bytes(blob)
            return

        url = item.get("url")
        if not url:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "图片接口既没返回 base64 也没返回 URL")
        try:
            with httpx.Client(timeout=_TIMEOUT, follow_redirects=True) as client:
                resp = client.get(url)
                resp.raise_for_status()
                target.write_bytes(resp.content)
        except httpx.HTTPError as exc:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"下载生成图片失败：{exc}") from exc

    @staticmethod
    def _normalize_size(size: str) -> str:
        """OpenAI 用 `1024x1024`，DashScope 用 `1024*1024`，按配置原样透传即可。"""
        return (size or "1024x1024").strip()
