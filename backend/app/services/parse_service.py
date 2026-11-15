"""链接解析服务：平台识别、短链展开、结果缓存、解析凭证签发。

解析性能要求（PRD 5.1-1：≤2 秒）依赖缓存；同一链接 5 分钟内重复解析直接命中缓存。
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.constants import (
    PARSE_BATCH_BUDGET,
    PARSE_CACHE_TTL,
    PARSE_MOCK_CACHE_TTL,
    PARSE_SHORT_CACHE_TTL,
    PARSE_TOKEN_TTL,
    PARSE_TOTAL_BUDGET,
    ErrorCode,
)
from app.core.errors import AppError
from app.db.session import SessionLocal
from app.services.parsers import registry
from app.services.parsers.base import ParseResult, extract_url, resolve_short_url
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_cache: dict[str, tuple[float, ParseResult]] = {}
_tokens: dict[str, tuple[float, ParseResult]] = {}
_short_cache: dict[str, tuple[float, str]] = {}


@dataclass
class CachedParse:
    result: ParseResult
    from_cache: bool


def _purge() -> None:
    now = time.time()
    for store in (_cache, _tokens, _short_cache):
        expired = [k for k, (ts, _) in store.items() if ts < now]
        for k in expired:
            store.pop(k, None)


def _resolve_short_cached(url: str) -> str:
    """短链 → 长链映射缓存：命中后不再发网络请求。

    短链目标不会变，缓存 1 小时是安全的；原实现每次解析（哪怕结果已命中
    缓存）都先展开一次，10~20s 的网络代价直接吃掉前端超时预算。
    """
    now = time.time()
    with _lock:
        hit = _short_cache.get(url)
        if hit and hit[0] > now:
            return hit[1]
    resolved = resolve_short_url(url)
    with _lock:
        _short_cache[url] = (now + PARSE_SHORT_CACHE_TTL, resolved)
    return resolved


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
            url = _resolve_short_cached(url)
        platform = registry.detect_platform(url)

        cache_key = f"{platform}:{url}:{int(expand_collection)}"
        if not force_refresh:
            with _lock:
                _purge()
                hit = _cache.get(cache_key)
            if hit:
                logger.debug("解析命中缓存：%s", url)
                return hit[1], ("模拟模式（缓存）" if hit[1].is_mock else None)

        # 整条链路共用一个绝对 deadline，各级通道按剩余预算分配 timeout；
        # 预算耗尽由 registry 抛 20006，不再静默降级成假数据。
        budget = max(1, min(self.settings.request_timeout(), PARSE_TOTAL_BUDGET))
        deadline = time.monotonic() + budget
        started = time.perf_counter()
        result, reason = registry.parse_with_fallback(
            url,
            platform=platform,
            expand_collection=expand_collection,
            settings=self.settings,
            deadline=deadline,
        )
        elapsed = (time.perf_counter() - started) * 1000
        logger.info("解析完成 platform=%s 耗时=%.0fms mock=%s", platform, elapsed, bool(reason))

        # 降级/模拟结果只短缓存：一次超时不该让接下来 5 分钟都拿到 is_mock 假数据
        ttl = PARSE_CACHE_TTL if not reason else PARSE_MOCK_CACHE_TTL
        with _lock:
            _cache[cache_key] = (time.time() + ttl, result)
        return result, reason

    def parse_batch(self, urls: list[str], *, expand_collection: bool = False) -> dict:
        """并发解析，单条失败不影响整体。

        原来 50 条纯串行，前端 30s 必然被打满。改为有上限并发（3），并用
        整体预算保证请求一定能返回：预算耗尽后剩余条目逐条标记 20006，
        不会让整个 HTTP 请求挂死。每个线程用独立 Session（SQLAlchemy 的
        Session 不是线程安全的），缓存与凭证仍由模块级锁保护。
        """
        deadline = time.monotonic() + PARSE_BATCH_BUDGET

        def one(raw: str) -> dict:
            if time.monotonic() >= deadline:
                return {
                    "url": raw,
                    "success": False,
                    "result": None,
                    "error": {"code": ErrorCode.PARSE_TIMEOUT, "message": "解析超时，请稍后重试"},
                }
            try:
                with SessionLocal() as db:
                    svc = ParseService(db)
                    result, _reason = svc.parse(raw, expand_collection=expand_collection)
                    data = result.to_dict()
                    # 批量解析同样签发凭证，前端下载时复用可省去二次解析
                    data["parse_token"] = svc.issue_token(result)
                return {"url": raw, "success": True, "result": data, "error": None}
            except AppError as exc:
                return {
                    "url": raw,
                    "success": False,
                    "result": None,
                    "error": {"code": exc.code, "message": exc.message},
                }
            except Exception as exc:  # noqa: BLE001 - 单条未知异常同样逐条返回
                logger.exception("批量解析单条失败：%s", raw)
                return {
                    "url": raw,
                    "success": False,
                    "result": None,
                    "error": {"code": ErrorCode.PARSE_FAILED, "message": f"解析失败：{exc}"},
                }

        workers = min(3, len(urls)) if urls else 1
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # map 保持与 urls 一致的顺序，前端按 url 回填结果
            items = list(pool.map(one, urls))
        success = sum(1 for item in items if item["success"])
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
