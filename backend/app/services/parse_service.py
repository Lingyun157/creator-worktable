"""链接解析服务：平台识别、短链展开、结果缓存、解析凭证签发。

解析性能要求（PRD 5.1-1：≤2 秒）依赖缓存；同一链接 5 分钟内重复解析直接命中缓存。
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.constants import PARSE_CACHE_TTL, PARSE_TOKEN_TTL, ErrorCode
from app.core.errors import AppError
from app.services.parsers import registry
from app.services.parsers.base import ParseResult, extract_url, resolve_short_url
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: dict[str, tuple[float, ParseResult]] = {}
_tokens: dict[str, tuple[float, ParseResult]] = {}


@dataclass
class CachedParse:
    result: ParseResult
    from_cache: bool


def _purge() -> None:
    now = time.time()
    for store in (_cache, _tokens):
        expired = [k for k, (ts, _) in store.items() if ts < now]
        for k in expired:
            store.pop(k, None)


class ParseService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.settings = SettingsService(db)

    # ------------------------------------------------------------------
    # 单条 / 批量解析
    # ------------------------------------------------------------------

    def parse(
        self,
        raw_url: str,
        *,
        expand_collection: bool = True,
        force_refresh: bool = False,
    ) -> tuple[ParseResult, str | None]:
        """返回 (解析结果, 降级原因)。降级原因非空表示处于模拟模式。"""
        from app.core.config import config

        url = extract_url(raw_url)
        # 模拟模式承诺「不下发真实网络请求」，因此短链展开也要跳过
        if not config.mock_mode:
            url = resolve_short_url(url)
        platform = registry.detect_platform(url)

        cache_key = f"{platform}:{url}:{int(expand_collection)}"
        if not force_refresh:
            with _lock:
                _purge()
                hit = _cache.get(cache_key)
            if hit:
                logger.debug("解析命中缓存：%s", url)
                return hit[1], ("模拟模式（缓存）" if hit[1].is_mock else None)

        started = time.perf_counter()
        result, reason = registry.parse_with_fallback(
            url, platform=platform, expand_collection=expand_collection, settings=self.settings
        )
        elapsed = (time.perf_counter() - started) * 1000
        logger.info("解析完成 platform=%s 耗时=%.0fms mock=%s", platform, elapsed, bool(reason))

        with _lock:
            _cache[cache_key] = (time.time() + PARSE_CACHE_TTL, result)
        return result, reason

    def parse_batch(self, urls: list[str], *, expand_collection: bool = False) -> dict:
        """逐条解析，单条失败不影响整体。"""
        items: list[dict] = []
        success = 0
        for raw in urls:
            try:
                result, _reason = self.parse(raw, expand_collection=expand_collection)
                data = result.to_dict()
                # 批量解析同样签发凭证（与单条 /parse 一致），前端下载时复用可省去
                # 二次解析；旧实现这里只做了 {**result} 的空拷贝，注释承诺的
                # 「签发解析凭证」从未真正生效
                data["parse_token"] = self.issue_token(result)
                items.append({"url": raw, "success": True, "result": data, "error": None})
                success += 1
            except AppError as exc:
                items.append(
                    {
                        "url": raw,
                        "success": False,
                        "result": None,
                        "error": {"code": exc.code, "message": exc.message},
                    }
                )
            except Exception as exc:  # noqa: BLE001 - 单条未知异常同样逐条返回
                logger.exception("批量解析单条失败：%s", raw)
                items.append(
                    {
                        "url": raw,
                        "success": False,
                        "result": None,
                        "error": {"code": ErrorCode.PARSE_FAILED, "message": f"解析失败：{exc}"},
                    }
                )
        return {
            "total": len(urls),
            "success_count": success,
            "failed_count": len(urls) - success,
            "items": items,
        }

    # ------------------------------------------------------------------
    # 解析凭证：下载时复用解析结果，避免二次解析
    # ------------------------------------------------------------------

    def issue_token(self, result: ParseResult) -> str:
        token = uuid.uuid4().hex
        with _lock:
            _purge()
            _tokens[token] = (time.time() + PARSE_TOKEN_TTL, result)
        return token

    def resolve_token(self, token: str) -> ParseResult:
        with _lock:
            _purge()
            hit = _tokens.get(token)
        if not hit:
            raise AppError(ErrorCode.PARSE_FAILED, "解析凭证已过期，请重新解析链接")
        return hit[1]

    # ------------------------------------------------------------------
    # 元信息
    # ------------------------------------------------------------------

    @staticmethod
    def platforms() -> dict:
        return {
            "platforms": registry.PLATFORM_META,
            "media_types": registry.media_type_options(),
        }

    def clear_cache(self) -> None:
        with _lock:
            _cache.clear()
