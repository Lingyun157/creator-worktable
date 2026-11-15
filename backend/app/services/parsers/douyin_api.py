"""抖音原生解析器：用 Playwright 浏览器上下文调用抖音 Web API。

## 为什么需要它

yt-dlp 的抖音适配需要 `s_v_web_id` 等 JS 生成的 cookie，单纯把浏览器 cookie
传给 yt-dlp 无法获取这些值，导致 `Fresh cookies` 错误。

本解析器用 Playwright 启动无头浏览器，在真实浏览器上下文中调用抖音 API，
能通过所有安全检查（Argus、a_bogus、uifid 等），稳定拿到视频信息与无水印直链。

## 调用链

`原生 API（Playwright）→ yt-dlp → 模拟模式`，任何一环成功即返回真实数据。
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.core.constants import ContentType, ErrorCode, MediaType, Platform, QualityCode
from app.core.errors import AppError
from app.services.parsers.base import (
    BaseParser,
    ParseItem,
    ParseQuality,
    ParseResult,
)
from app.services.parsers.cookie_utils import normalize_cookie_to_dict, normalize_cookie_to_header

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

DETAIL_API = "https://www.douyin.com/aweme/v1/web/aweme/detail/"


class DouyinApiError(RuntimeError):
    """原生接口不可用。"""


def _parse_cookie_str(cookies: str | None) -> dict[str, str]:
    """把 cookie 字符串解析成 dict，自动处理多种格式（Header/Netscape/JSON）。"""
    return normalize_cookie_to_dict(cookies)


def _fetch_detail_via_playwright(
    video_id: str,
    user_cookies: dict[str, str],
    timeout: int = 30,
) -> dict[str, Any]:
    """用 Playwright 无头浏览器调用抖音 detail API。

    在真实浏览器上下文中发 fetch 请求，能通过 Argus / a_bogus / uifid 全部检查。
    """
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise DouyinApiError("playwright 未安装，无法解析抖音") from exc

    cookie_list = [
        {"name": k, "value": v, "domain": ".douyin.com", "path": "/"}
        for k, v in user_cookies.items()
    ]
    # page.evaluate 没有超时参数，风控挂起时会无限等，必须在浏览器侧给
    # fetch 一个硬期限；留出 3s 给浏览器启动与页面加载
    fetch_timeout_ms = max(3000, int(timeout) * 1000 - 3000)

    # 构造在浏览器中执行的 JS（参数直接内联，避免 Playwright 参数传递问题）
    fetch_js = """
    async () => {
        try {
            const params = new URLSearchParams({
                aweme_id: '%s',
                device_platform: 'webapp',
                aid: '6383',
                channel: 'channel_pc_web',
                update_version_code: '170400',
                pc_client_type: '1',
                version_code: '190500',
                version_name: '19.5.0',
                cookie_enabled: 'true',
                screen_width: '1920',
                screen_height: '1080',
                browser_language: 'zh-CN',
                browser_platform: 'Win32',
                browser_name: 'Chrome',
                browser_version: '131.0.0.0',
                browser_online: 'true',
                engine_name: 'Blink',
                engine_version: '131.0.0.0',
                os_name: 'Windows',
                os_version: '10',
                cpu_core_num: '16',
                device_memory: '16',
                platform: 'PC',
                downlink: '10',
                effective_type: '4g',
                round_trip_time: '50',
            });
            const url = '%s' + '?' + params.toString();
            const ctrl = new AbortController();
            const timer = setTimeout(() => ctrl.abort(), %d);
            let resp;
            try {
                resp = await fetch(url, { credentials: 'include', signal: ctrl.signal });
            } finally {
                clearTimeout(timer);
            }
            const text = await resp.text();
            return { status: resp.status, body: text };
        } catch (e) {
            return { status: 0, body: e.message };
        }
    }
    """ % (video_id, DETAIL_API, fetch_timeout_ms)

    browser = None
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(user_agent=UA)
            if cookie_list:
                context.add_cookies(cookie_list)

            page = context.new_page()
            page.set_default_timeout(timeout * 1000)
            page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=timeout * 1000)
            # 原来固定等 5s，每条抖音解析都先吃掉前端 10s 预算的一半；
            # 只给页面 JS 初始化留 1s，domcontentloaded 后签名脚本通常已就绪
            page.wait_for_timeout(1000)

            result = page.evaluate(fetch_js)
    except Exception as exc:  # noqa: BLE001
        raise DouyinApiError(f"Playwright 调用失败：{exc}") from exc
    finally:
        # 异常路径也必须关浏览器，否则残留 Chromium 进程持续吃内存/CPU，
        # 后续解析会越来越慢
        if browser is not None:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass

    status = result.get("status", 0)
    body = result.get("body", "")

    if status != 200:
        raise DouyinApiError(f"抖音接口返回 HTTP {status}：{body[:200]}")

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        raise DouyinApiError("抖音接口返回内容无法解析") from exc

    detail = (payload.get("aweme_detail") or {}) if isinstance(payload, dict) else {}
    if not detail:
        status_code = payload.get("status_code") if isinstance(payload, dict) else None
        msg = payload.get("status_msg", "") if isinstance(payload, dict) else ""
        if status_code == 0 and not msg:
            raise DouyinApiError("未获取到视频详情（cookie 可能已过期，请在设置中重新填写）")
        raise DouyinApiError(f"抖音接口返回异常：code={status_code} msg={msg}")

    return detail


def _normalize_url(url: str) -> str:
    """统一成绝对 HTTPS 地址。"""
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http://"):
        return "https://" + url[7:]
    return url


def _pick_cdn_url(urls: list[str], *, prefer_clean: bool = True) -> str | None:
    """从 play_addr.url_list 里挑能真正拿到该档位分辨率的直链。

    `aweme/v1/play/?...&line=0` 是官方「默认档」播放接口：即使它来自
    1080P/1440P 档位，服务端仍按 line=0 下发默认低清流（实测 1024x576）。
    只有 douyinvod.com 的 CDN 直链绑定具体转码档位，必须优先取它，否则
    无论用户选 1080P 还是原画，下载到的都是同一个低清文件。
    """
    candidates = [u for u in urls if isinstance(u, str) and u]
    if not candidates:
        return None

    cdn = [u for u in candidates if "douyinvod.com" in u]
    if cdn:
        picked = cdn[-1] if (prefer_clean and len(cdn) > 1) else cdn[0]
        return _normalize_url(picked)

    # 没有 CDN 直链时退回官方地址：prefer_clean 取最后一个（无水印分发）
    picked = candidates[-1] if prefer_clean else candidates[0]
    return _normalize_url(picked)


def _quality_code_of(height: int) -> str:
    """按实际高度映射到项目清晰度枚举。"""
    if height >= 2160:
        return QualityCode.Q4K
    if height >= 1080:
        return QualityCode.Q1080P
    if height >= 720:
        return QualityCode.Q720P
    if height >= 480:
        return QualityCode.Q480P
    return QualityCode.Q360P


# 各清晰度档位允许的最大高度，与 yt-dlp 通道的 QUALITY_HEIGHT 语义一致：
# 选不超过目标高度的最高档。
_QUALITY_MAX_HEIGHT: dict[str, int] = {
    QualityCode.Q4K: 2160,
    QualityCode.Q1080P: 1080,
    QualityCode.Q720P: 720,
    QualityCode.Q480P: 480,
    QualityCode.Q360P: 360,
}


def _ranked_rates(detail: dict[str, Any], *, prefer_clean: bool = True) -> list[dict[str, Any]]:
    """把 video.bit_rate 整理成按「分辨率优先、码率次之」降序的档位列表。

    不能按 bit_rate 数值排序：抖音会混排 H.264 / H.265 转码，高效编码的
    1080P 码率可能低于低分辨率档（实测 1920x1080@656kbps 排在
    1280x720@1070kbps 之后），按码率排序会把 720P 当成最高画质。
    """
    video = detail.get("video") or {}
    rates: list[dict[str, Any]] = []
    for rate in video.get("bit_rate") or []:
        play = rate.get("play_addr") or {}
        urls = play.get("url_list") or []
        if not urls:
            continue
        url = _pick_cdn_url(urls, prefer_clean=prefer_clean)
        if not url:
            continue
        height = int(play.get("height") or 0)
        rates.append({
            "height": height,
            "width": int(play.get("width") or 0),
            "bit_rate": int(rate.get("bit_rate") or 0),
            "gear": rate.get("gear") or "",
            "url": url,
            "code": _quality_code_of(height),
        })
    rates.sort(key=lambda r: (r["height"], r["bit_rate"]), reverse=True)
    return rates


def _quality_choices(rates: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """为每个清晰度码选出实际档位，保证 UI 标签与下载档位完全一致。

    `original` 指向最高档；其余档位选「不超过目标高度的最高分辨率」，
    与 yt-dlp 的 `bestvideo[height<=H]` 语义保持一致。
    """
    if not rates:
        return {}
    lowest = min(rates, key=lambda r: r["height"])
    choices: dict[str, dict[str, Any]] = {QualityCode.ORIGINAL: rates[0]}
    for code, cap in _QUALITY_MAX_HEIGHT.items():
        eligible = [r for r in rates if r["height"] <= cap]
        # 没有恰好不超过目标的档位时（如全部为 576P 却选了 480P），
        # 退回最低档，避免缺 URL 导致下载失败
        choices[code] = (
            max(eligible, key=lambda r: (r["height"], r["bit_rate"])) if eligible else lowest
        )
    return choices


def _build_quality_urls(rates: list[dict[str, Any]]) -> dict[str, str]:
    """构建 `清晰度码 -> 直链`，供下载阶段按用户选择取用。"""
    return {code: rate["url"] for code, rate in _quality_choices(rates).items()}


def _build_qualities(rates: list[dict[str, Any]]) -> list[ParseQuality]:
    """从档位列表构建画质选项，标签取自实际会下载的那一档。"""
    choices = _quality_choices(rates)
    qualities: list[ParseQuality] = []

    best = choices.get(QualityCode.ORIGINAL)
    if best:
        qualities.append(
            ParseQuality(
                code=QualityCode.ORIGINAL,
                label=f"原画质 {best['height']}P（无水印）",
                format="mp4",
                bitrate=best["bit_rate"],
            )
        )

    seen_height: set[int] = set()
    for code in _QUALITY_MAX_HEIGHT:
        rate = choices.get(code)
        if not rate or rate["height"] in seen_height:
            continue
        seen_height.add(rate["height"])
        label = f"{rate['height']}P"
        if rate["gear"]:
            label = f"{label}（{rate['gear']}）"
        qualities.append(
            ParseQuality(
                code=code,
                label=label,
                format="mp4",
                bitrate=rate["bit_rate"],
                size=None,
            )
        )

    if not qualities:
        qualities = [ParseQuality(code=QualityCode.ORIGINAL, label="原画质", format="mp4")]

    return qualities


def _extract_video_url(detail: dict[str, Any], *, prefer_clean: bool = True) -> str | None:
    """提取视频直链。

    抖音的 ``play_addr.url_list`` 里，最后一个地址通常是不带 App 水印的那份；
    设置项 ``download.remove_watermark`` 关闭时取首个地址（官方默认分发）。

    注意这只是**抖音**的情况：抖音水印是客户端播放时叠加的 UI，文件本身干净；
    B站 的水印是投稿时由 UP 主开启、服务端烧进像素的，没有第二份可选。
    """
    video = detail.get("video") or {}
    play_addr = video.get("play_addr") or {}
    urls = play_addr.get("url_list") or []
    return _pick_cdn_url(urls, prefer_clean=prefer_clean)


class DouyinApiParser(BaseParser):
    """基于 Playwright 的抖音原生解析器。"""

    platform = Platform.DOUYIN
    url_patterns = (r"douyin\.com", r"iesdouyin\.com")
    id_patterns = (
        r"/video/(\d{6,})",
        r"modal_id=(\d{6,})",
        r"/note/(\d{6,})",
        r"v\.douyin\.com/([0-9A-Za-z_-]+)",
    )

    def __init__(
        self,
        *,
        cookies: str | None = None,
        timeout: int = 30,
        remove_watermark: bool = True,
    ) -> None:
        self.cookies = cookies
        self.timeout = timeout
        # 对应设置项 download.remove_watermark，关闭时取官方默认分发地址
        self.remove_watermark = remove_watermark

    def parse(self, url: str, *, expand_collection: bool = True) -> ParseResult:
        self._ensure_supported(url)

        video_id = self.extract_id(url)
        if not video_id:
            raise DouyinApiError("无法从链接中识别视频 ID")

        user_cookies = _parse_cookie_str(self.cookies)
        detail = _fetch_detail_via_playwright(video_id, user_cookies, timeout=self.timeout)

        return self._build_result(url, detail)

    def _build_result(self, url: str, detail: dict[str, Any]) -> ParseResult:
        aweme_id = str(detail.get("aweme_id") or "")
        desc = detail.get("desc") or "未命名素材"
        author = detail.get("author") or {}
        video = detail.get("video") or {}

        # 封面
        cover = ""
        cover_url = video.get("cover") or {}
        if isinstance(cover_url, dict):
            url_list = cover_url.get("url_list") or []
            cover = url_list[0] if url_list else ""

        # 时长
        duration = None
        raw_dur = video.get("duration") or detail.get("duration")
        if raw_dur:
            duration = int(raw_dur) / 1000 if int(raw_dur) > 1000 else float(raw_dur)

        # 直链：优先用 bit_rate 里的最高画质档，而不是 video.play_addr。
        # 顶层 play_addr 只是默认播放档（实测 1024x576），固定取它会让
        # 1080P / 原画选择全部失效。
        rates = _ranked_rates(detail, prefer_clean=self.remove_watermark)
        quality_urls = _build_quality_urls(rates)
        direct_url = quality_urls.get(QualityCode.ORIGINAL) or _extract_video_url(
            detail, prefer_clean=self.remove_watermark
        )

        qualities = _build_qualities(rates)

        # 媒体类型
        media_types = [MediaType.VIDEO, MediaType.AUDIO]
        if cover:
            media_types.append(MediaType.IMAGE)

        item = ParseItem(
            item_id=aweme_id,
            index=1,
            title=desc,
            url=url,
            duration=duration,
            cover_url=cover or None,
            qualities=qualities,
            available_media_types=media_types,
            watermark_free=True,
            extra={
                "aweme_id": aweme_id,
                "direct_url": direct_url,
                "quality_urls": quality_urls,
                "native": "douyin",
            },
        )

        return ParseResult(
            platform=Platform.DOUYIN,
            url=url,
            content_id=aweme_id,
            content_type=ContentType.VIDEO,
            title=desc,
            author_name=author.get("nickname") or "",
            author_id=str(author.get("uid") or author.get("short_id") or ""),
            author_avatar="",
            cover_url=cover or None,
            duration=duration,
            description=(detail.get("desc") or "")[:2000],
            is_collection=False,
            items=[item],
            is_mock=False,
            parse_source="douyin-api",
        )


def is_available(*, timeout: int = 8) -> bool:
    """轻量探测原生接口是否可用。"""
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            browser.close()
        return True
    except Exception:  # noqa: BLE001
        return False


# --------------------------------------------------------------------------
# 下载
# --------------------------------------------------------------------------


def download_direct(
    *,
    direct_url: str,
    target: Path,
    cookies: str | None = None,
    timeout: int = 30,
    on_progress: Callable[[float, int, int, int | None, float | None], None] | None = None,
    check_control: Callable[[], None] | None = None,
    max_attempts: int = 6,
) -> tuple[Path, int]:
    """直接下载抖音无水印视频直链，支持断点续传。

    返回 `(落盘路径, 字节数)`。
    """
    import time

    import httpx

    target.parent.mkdir(parents=True, exist_ok=True)

    base_headers = {
        "User-Agent": UA,
        "Referer": "https://www.douyin.com/",
    }
    norm_cookies = normalize_cookie_to_header(cookies)
    if norm_cookies:
        base_headers["Cookie"] = norm_cookies

    received = 0
    total = 0
    started = time.time()
    last_error: Exception | None = None

    def report(final: bool = False) -> None:
        if not on_progress:
            return
        elapsed = max(time.time() - started, 1e-6)
        speed = int(received / elapsed)
        if final:
            on_progress(100.0, received, received or total, None, None)
            return
        percent = (received / total * 100) if total else 0.0
        eta = ((total - received) / speed) if (total and speed) else None
        on_progress(percent, received, total, speed, eta)

    current_url = direct_url

    with httpx.Client(timeout=httpx.Timeout(timeout * 2.0, read=timeout * 2.0), follow_redirects=True) as client:
        with target.open("wb") as fh:
            for attempt in range(1, max_attempts + 1):
                headers = dict(base_headers)
                resume_from = received
                if resume_from:
                    headers["Range"] = f"bytes={resume_from}-"

                try:
                    with client.stream("GET", current_url, headers=headers) as resp:
                        if resp.status_code == 416:
                            break
                        if resp.status_code not in (200, 206):
                            raise DouyinApiError(f"下载地址返回 HTTP {resp.status_code}")

                        if resp.status_code == 200 and resume_from:
                            logger.warning("CDN 忽略 Range 请求，重启下载（已丢弃 %d 字节）", resume_from)
                            fh.seek(0)
                            fh.truncate()
                            received = 0

                        declared = int(resp.headers.get("content-length") or 0)
                        if declared:
                            total = received + declared if resp.status_code == 206 else declared

                        for chunk in resp.iter_bytes(1024 * 256):
                            if check_control is not None:
                                check_control()
                            if not chunk:
                                continue
                            fh.write(chunk)
                            received += len(chunk)
                            report()

                    if total and received < total:
                        raise DouyinApiError(f"连接提前关闭（收到 {received} / 期望 {total} 字节）")
                    break
                except (httpx.HTTPError, DouyinApiError) as exc:
                    last_error = exc
                    if check_control is not None:
                        check_control()
                    if attempt >= max_attempts:
                        break
                    backoff = min(2 ** (attempt - 1), 8)
                    logger.warning(
                        "抖音下载中断（第 %d/%d 次，已收到 %.1f MB）：%s；%.0fs 后从断点续传",
                        attempt, max_attempts, received / 1048576, exc, backoff,
                    )
                    time.sleep(backoff)

    if total and received < total:
        raise DouyinApiError(
            f"下载未完成：已获取 {received / 1048576:.1f} MB / 共 {total / 1048576:.1f} MB"
            f"（网络中断且续传失败，最后错误：{last_error}）"
        )
    if received == 0:
        raise DouyinApiError(f"下载失败：未获取到任何数据（最后错误：{last_error}）")

    report(final=True)
    return target, received


__all__ = [
    "DouyinApiError",
    "DouyinApiParser",
    "download_direct",
    "is_available",
]
