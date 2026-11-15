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


def _build_qualities(detail: dict[str, Any]) -> list[ParseQuality]:
    """从 detail 中提取画质列表。"""
    qualities: list[ParseQuality] = []

    video = detail.get("video") or {}
    bit_rate = video.get("bit_rate") or []

    # 按 bitrate 从高到低排序
    sorted_rates = sorted(bit_rate, key=lambda x: x.get("bit_rate", 0), reverse=True)

    seen: set[str] = set()
    for rate in sorted_rates:
        br = rate.get("bit_rate") or 0
        play = rate.get("play_addr") or {}
        urls = play.get("url_list") or []
        if not urls:
            continue

        height = play.get("height") or 0
        if height >= 1080:
            code = QualityCode.Q1080P
        elif height >= 720:
            code = QualityCode.Q720P
        elif height >= 480:
            code = QualityCode.Q480P
        else:
            code = QualityCode.Q360P

        if code in seen:
            continue
        seen.add(code)

        label = f"{height}P"
        gear = rate.get("gear") or ""
        if gear:
            label = f"{label}（{gear}）"

        qualities.append(
            ParseQuality(
                code=code,
                label=label,
                format="mp4",
                bitrate=br,
                size=None,
            )
        )

    # 原画质置顶
    qualities.insert(
        0,
        ParseQuality(code=QualityCode.ORIGINAL, label="原画质（无水印）", format="mp4"),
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
    if not urls:
        return None

    if not prefer_clean:
        url = urls[0]
    elif len(urls) > 1:
        url = urls[-1]
    else:
        url = urls[0]

    # 替换为 HTTPS
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("http://"):
        url = "https://" + url[7:]

    return url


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

        # 直链
        direct_url = _extract_video_url(detail, prefer_clean=self.remove_watermark)

        qualities = _build_qualities(detail)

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
