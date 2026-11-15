"""B站原生解析器：直接调用 B站公开 Web API，不依赖 yt-dlp。

## 为什么需要它

yt-dlp 的 B站适配在部分网络环境会被风控拦截（HTTP 412 Precondition Failed），
而 B站的公开接口 `x/web-interface/view` 与 `x/player/playurl` 在**无 Cookie** 情况下
仍可正常访问，能返回标题、作者、封面、时长、分P 与**渐进式 MP4 直链**。

优势：
- 无需登录凭证即可工作，实测最高可拿到 **720P**（qn=64），直链为完整 mp4；
- 渐进式 MP4 不需要 ffmpeg 合流，因此在未安装 ffmpeg 的机器上也能真实下载；
- 请求量小、解析耗时通常 < 1s（PRD 5.1-1 要求 ≤2s）。

## 降级链

`原生 API → yt-dlp → 模拟模式`，任何一环成功即返回真实数据，
全部失败才降级为模拟结果并保留失败原因。
"""

from __future__ import annotations

import logging
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app.core.config import config
from app.core.constants import ContentType, ErrorCode, MediaType, Platform, QualityCode
from app.core.errors import AppError
from app.services.parsers.base import (
    BaseParser,
    ParseItem,
    ParseQuality,
    ParseResult,
    format_qualities_from_formats,
)
from app.services.parsers.cookie_utils import normalize_cookie_to_header

logger = logging.getLogger(__name__)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
BASE_HEADERS = {"User-Agent": UA, "Referer": "https://www.bilibili.com/"}

VIEW_API = "https://api.bilibili.com/x/web-interface/view"
PLAYURL_API = "https://api.bilibili.com/x/player/playurl"
SEASON_API = "https://api.bilibili.com/x/polymer/web-space/seasons_archives_list"

#: B站清晰度代码 -> 统一 QualityCode
QN_TO_QUALITY: dict[int, str] = {
    127: QualityCode.Q4K,   # 8K
    126: QualityCode.Q4K,   # 杜比视界
    125: QualityCode.Q4K,   # HDR
    120: QualityCode.Q4K,   # 4K
    116: QualityCode.Q1080P,  # 1080P60
    112: QualityCode.Q1080P,  # 1080P+
    80: QualityCode.Q1080P,
    74: QualityCode.Q720P,  # 720P60
    64: QualityCode.Q720P,
    32: QualityCode.Q480P,
    16: QualityCode.Q360P,
}

#: 统一 QualityCode -> 首选 B站 qn（服务端会按权限自动降级）
QUALITY_TO_QN: dict[str, int] = {
    QualityCode.ORIGINAL: 127,
    QualityCode.Q4K: 120,
    QualityCode.Q1080P: 80,
    QualityCode.Q720P: 64,
    QualityCode.Q480P: 32,
    QualityCode.Q360P: 16,
    QualityCode.AUDIO_ONLY: 64,
}

#: 统一 QualityCode -> DASH 轨道高度上限（0 表示不设限，取平台实际最高）
#: 注意：不能用 qn 数值直接当上限——1080P60(id=116)/1080P+(id=112) 的 id 都大于
#: 1080P(id=80)，按 id 比较会把「请求 1080P」误判成无权限，也可能越过用户所选档位。
QUALITY_MAX_HEIGHT: dict[str, int] = {
    QualityCode.ORIGINAL: 0,
    QualityCode.Q4K: 2160,
    QualityCode.Q1080P: 1080,
    QualityCode.Q720P: 720,
    QualityCode.Q480P: 480,
    QualityCode.Q360P: 360,
    QualityCode.AUDIO_ONLY: 720,
}

QUALITY_LABELS: dict[int, str] = {
    127: "8K 超高清",
    126: "杜比视界",
    125: "HDR 真彩",
    120: "4K 超清",
    116: "1080P60",
    112: "1080P+",
    80: "1080P 高清",
    74: "720P60",
    64: "720P 准高清",
    32: "480P 清晰",
    16: "360P 流畅",
}


class BilibiliApiError(RuntimeError):
    """原生接口不可用（网络异常 / 接口变更 / 内容不可访问）。"""


# --------------------------------------------------------------------------
# HTTP 客户端
# --------------------------------------------------------------------------


class BilibiliApiClient:
    def __init__(
        self,
        *,
        cookies: str | None = None,
        timeout: int = 15,
        deadline: float | None = None,
    ) -> None:
        headers = dict(BASE_HEADERS)
        # 归一化：用户可能粘 Netscape / JSON / Header 三种格式，统一成 Header 字符串，
        # 避免「粘错格式 → cookie 失效 → 拿到限免带水印档」
        norm = normalize_cookie_to_header(cookies)
        if norm:
            headers["Cookie"] = norm
        self._cookies = norm
        self._timeout = timeout
        self._deadline = deadline
        self._client = httpx.Client(timeout=timeout, follow_redirects=True, headers=headers)

    def _request_timeout(self) -> float:
        """每次请求按整条链路的剩余预算收紧。

        合集有多分P 时 playurl 是串行发的，只设单次 30s 超时挡不住
        N × 30s 的总耗时；用 deadline 把总时长压在预算内。
        """
        if self._deadline is None:
            return float(self._timeout)
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise BilibiliApiError("解析预算已耗尽")
        return min(float(self._timeout), left)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "BilibiliApiClient":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _get_json(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self._client.get(url, params=params, timeout=self._request_timeout())
        except httpx.HTTPError as exc:
            raise BilibiliApiError(f"请求失败：{exc}") from exc
        if resp.status_code != 200:
            raise BilibiliApiError(f"接口返回 HTTP {resp.status_code}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise BilibiliApiError("接口返回内容无法解析") from exc

        code = payload.get("code")
        if code == 0:
            return payload.get("data") or {}

        message = payload.get("message") or f"code={code}"
        # B站 业务码 -> 统一错误码：确定性的结论直接上抛，不做降级重试
        if code in (-404, 62002, 62003):
            raise AppError(ErrorCode.PARSE_NOT_FOUND, f"作品不存在或已被删除（{message}）")
        if code in (-403, -10403, 62004, 62005):
            raise AppError(ErrorCode.PARSE_FORBIDDEN, f"该内容需要登录或存在访问权限限制（{message}）")
        if code in (-400, -412):
            raise AppError(ErrorCode.INVALID_URL, f"链接无法被平台识别（{message}）")
        raise BilibiliApiError(f"接口返回异常：{message}")

    # ---------- 接口封装 ----------

    def view(self, bvid: str) -> dict[str, Any]:
        return self._get_json(VIEW_API, {"bvid": bvid})

    def view_by_aid(self, aid: int) -> dict[str, Any]:
        return self._get_json(VIEW_API, {"aid": aid})

    def playurl(
        self,
        *,
        bvid: str,
        cid: int,
        qn: int = 127,
        fnval: int = 0,
        fourk: int = 1,
    ) -> dict[str, Any]:
        """取播放地址。

        - ``fnval=0``（默认）：渐进式 MP4（单文件，无需 ffmpeg 合流）；该格式编码帧率
          封顶 30fps，且无 60fps / 4K 等高帧率高清晰度档。
        - ``fnval=16``：DASH 流，返回分离的视频轨 + 音频轨，包含 60fps（1080P60/720P60）、
          4K 等高帧率高清晰度档；需分别下载后用 ffmpeg 合流。
        """
        return self._get_json(
            PLAYURL_API,
            {"bvid": bvid, "cid": cid, "qn": qn, "fnval": fnval, "fourk": fourk},
        )

    def season_archives(self, *, mid: int, season_id: int, page: int = 1, page_size: int = 30) -> dict[str, Any]:
        return self._get_json(
            SEASON_API,
            {"mid": mid, "season_id": season_id, "page_num": page, "page_size": page_size},
        )


# --------------------------------------------------------------------------
# 解析器
# --------------------------------------------------------------------------


class BilibiliApiParser(BaseParser):
    """基于公开 Web API 的 B站解析器。"""

    platform = Platform.BILIBILI
    url_patterns = (r"bilibili\.com", r"b23\.tv", r"acg\.tv", r"bilibili\.tv")
    id_patterns = (
        r"(BV[0-9A-Za-z]{10})",
        r"/video/av(\d+)",
        r"[?&]bvid=(BV[0-9A-Za-z]{10})",
        r"b23\.tv/([0-9A-Za-z]+)",
    )

    def __init__(
        self,
        *,
        cookies: str | None = None,
        timeout: int = 15,
        deadline: float | None = None,
    ) -> None:
        self.cookies = cookies
        self.timeout = timeout
        self.deadline = deadline

    # ---------- 主入口 ----------

    def parse(self, url: str, *, expand_collection: bool = True) -> ParseResult:
        self._ensure_supported(url)
        bvid = self._extract_bvid(url)
        if not bvid:
            raise BilibiliApiError("无法从链接中识别 BV 号")

        with BilibiliApiClient(
            cookies=self.cookies, timeout=self.timeout, deadline=self.deadline
        ) as client:
            try:
                data = client.view(bvid)
            except AppError:
                raise
            except BilibiliApiError as exc:
                raise BilibiliApiError(str(exc)) from exc
            return self._build(client, url, data, expand_collection=expand_collection)

    # ---------- 组装 ----------

    def _build(
        self,
        client: BilibiliApiClient,
        url: str,
        data: dict[str, Any],
        *,
        expand_collection: bool,
    ) -> ParseResult:
        bvid = data.get("bvid") or ""
        aid = data.get("aid")
        pages = data.get("pages") or []
        owner = data.get("owner") or {}
        is_multi = len(pages) > 1

        items: list[ParseItem] = []
        for page in pages or [{}]:
            cid = page.get("cid") or data.get("cid")
            index = int(page.get("page") or 1)
            title = page.get("part") if is_multi else data.get("title")
            item_url = f"https://www.bilibili.com/video/{bvid}" + (f"?p={index}" if is_multi else "")
            qualities = self._qualities(client, bvid=bvid, cid=cid)
            items.append(
                ParseItem(
                    item_id=f"{bvid}_p{index}" if is_multi else bvid,
                    index=index,
                    title=title or data.get("title") or "未命名素材",
                    url=item_url,
                    duration=float(page.get("duration") or data.get("duration") or 0) or None,
                    cover_url=data.get("pic"),
                    qualities=qualities,
                    available_media_types=[MediaType.VIDEO, MediaType.AUDIO, MediaType.IMAGE],
                    watermark_free=True,
                    extra={
                        "bvid": bvid,
                        "aid": aid,
                        "cid": cid,
                        "qn": 127,
                        "native": "bilibili",
                    },
                )
            )
            if not expand_collection and len(items) >= 20:
                break

        if not items:
            raise BilibiliApiError("未获取到任何可下载的分P")

        first = items[0]
        return ParseResult(
            platform=Platform.BILIBILI,
            url=url,
            content_id=bvid,
            content_type=ContentType.PART if is_multi else ContentType.VIDEO,
            title=data.get("title") or "未命名素材",
            author_name=owner.get("name") or "",
            author_id=str(owner.get("mid") or ""),
            author_avatar=owner.get("face") or "",
            cover_url=data.get("pic"),
            duration=float(data.get("duration") or 0) or None,
            description=(data.get("desc") or "")[:2000],
            is_collection=is_multi,
            items=items,
            is_mock=False,
            parse_source="bilibili-api",
        )

    def _qualities(self, client: BilibiliApiClient, *, bvid: str, cid: int | None) -> list[ParseQuality]:
        """把 accept_quality / accept_description 映射成统一清晰度列表。"""
        if not cid:
            return [ParseQuality(code=QualityCode.ORIGINAL, label="原画质", format="mp4")]
        try:
            play = client.playurl(bvid=bvid, cid=int(cid), qn=127)
        except (BilibiliApiError, AppError) as exc:
            logger.debug("playurl 探测清晰度失败，回退默认档位：%s", exc)
            return [ParseQuality(code=QualityCode.ORIGINAL, label="原画质", format="mp4")]

        accepted = play.get("accept_quality") or []
        descriptions = play.get("accept_description") or []
        durl = play.get("durl") or []
        size_by_qn = {}
        for seg in durl:
            size_by_qn[play.get("quality")] = seg.get("size")

        out: list[ParseQuality] = [
            ParseQuality(code=QualityCode.ORIGINAL, label="原画质（平台最高可用）", format="mp4")
        ]
        seen: set[str] = set()
        for pos, qn in enumerate(accepted):
            code = QN_TO_QUALITY.get(int(qn))
            if not code or code in seen:
                continue
            seen.add(code)
            label = (
                descriptions[pos]
                if pos < len(descriptions)
                else QUALITY_LABELS.get(int(qn), f"{qn}P")
            )
            out.append(
                ParseQuality(
                    code=code,
                    label=str(label),
                    format="mp4",
                    size=size_by_qn.get(int(qn)),
                )
            )
        return out

    # ---------- 工具 ----------

    def _extract_bvid(self, url: str) -> str | None:
        m = re.search(r"(BV[0-9A-Za-z]{10})", url)
        return m.group(1) if m else None


# --------------------------------------------------------------------------
# 下载
# --------------------------------------------------------------------------


_BVID_RE = re.compile(r"(BV[0-9A-Za-z]{10})")


def resolve_bvid_cid(
    *,
    url: str = "",
    content_id: str = "",
    item_index: int | None = None,
    cookies: str | None = None,
    timeout: int = 15,
) -> tuple[str | None, int | None]:
    """从链接/内容 ID 兜底解析出 `(bvid, cid)`。

    用于历史下载记录（`item_extra` 为空）也能走原生直连通道：
    先正则取 BV 号，再调 view 接口按分P序号取出 cid。
    """
    match = _BVID_RE.search(str(url or "")) or _BVID_RE.search(str(content_id or ""))
    if not match:
        return None, None
    bvid = match.group(1)

    try:
        with BilibiliApiClient(cookies=cookies, timeout=timeout) as client:
            data = client.view(bvid)
    except Exception as exc:  # noqa: BLE001 - 兜底失败则交回调用方决定
        logger.debug("兜底解析 bvid=%s 的 cid 失败：%s", bvid, exc)
        return bvid, None

    pages = data.get("pages") or []
    page = None
    if pages:
        wanted = int(item_index or 1)
        page = next((p for p in pages if int(p.get("page") or 1) == wanted), None) or pages[0]
    cid = (page or {}).get("cid") or data.get("cid")
    try:
        return bvid, int(cid) if cid else None
    except (TypeError, ValueError):
        return bvid, None


def resolve_play_url(    *,
    bvid: str,
    cid: int,
    quality: str = QualityCode.ORIGINAL,
    cookies: str | None = None,
    timeout: int = 15,
) -> tuple[str, int, int]:
    """解析出可直连下载的 mp4 地址。

    返回 `(下载地址, 实际清晰度 qn, 文件大小字节)`。
    B站会按账号权限自动降级，因此实际 qn 可能低于请求值。
    """
    qn = QUALITY_TO_QN.get(quality, 127)
    with BilibiliApiClient(cookies=cookies, timeout=timeout) as client:
        play = client.playurl(bvid=bvid, cid=cid, qn=qn)

    durl = play.get("durl") or []
    if not durl:
        raise BilibiliApiError("接口未返回可下载的视频流（可能需要在设置中配置 Cookie）")

    segment = durl[0]
    url = segment.get("url")
    if not url:
        raise BilibiliApiError("接口返回的下载地址为空")

    # 多段（少见）：只有安装了 ffmpeg 才能合并，这里明确报错而不是静默取第一段
    if len(durl) > 1:
        raise BilibiliApiError(
            f"该素材被拆分为 {len(durl)} 段，需要 ffmpeg 合并后才能下载；"
            "请在「设置 → 外部工具」中配置 ffmpeg 后重试"
        )

    return str(url), int(play.get("quality") or qn), int(segment.get("size") or 0)


# --------------------------------------------------------------------------
# DASH 解析 / 下载（fnval=16，支持 60fps / 高清晰度，需 ffmpeg 合流）
# --------------------------------------------------------------------------

_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)")


def _parse_fps(frame_rate: str | int | None) -> float:
    """B站 DASH 的 frame_rate 形如 ``"60.000"`` / ``"30.000"``，解析成数字。"""
    if frame_rate is None:
        return 0.0
    if isinstance(frame_rate, (int, float)):
        return float(frame_rate)
    m = _FPS_RE.search(frame_rate)
    return float(m.group(1)) if m else 0.0


def resolve_dash(
    *,
    bvid: str,
    cid: int,
    quality: str = QualityCode.ORIGINAL,
    cookies: str | None = None,
    timeout: int = 15,
) -> tuple[str, str | None, int, float, int, int]:
    """解析 DASH 流，选最优视频轨 + 最高音频轨。

    返回 ``(视频直链, 音频直链|None, 实际 qn, 帧率, 宽, 高)``。

    选流策略：先按请求档位算出**高度上限**（原画质不设限），在不超过上限的视频轨里
    按 **分辨率更高 → 帧率更高 → 码率更高** 排序取最优，从而让大会员拿到
    1080P60（id=116）/720P60（id=74）/4K，普通用户拿到 1080P/720P 30fps。
    """
    qn = QUALITY_TO_QN.get(quality, 127)
    max_height = QUALITY_MAX_HEIGHT.get(quality, 0)
    with BilibiliApiClient(cookies=cookies, timeout=timeout) as client:
        play = client.playurl(bvid=bvid, cid=cid, qn=qn, fnval=16, fourk=1)

    dash = play.get("dash")
    if not dash:
        raise BilibiliApiError("该素材未返回 DASH 流（可能 cookie 权限不足或已降级），请改用渐进流通道")
    videos = dash.get("video") or []
    audios = dash.get("audio") or []
    if not videos:
        raise BilibiliApiError("DASH 未包含可用视频轨")

    def _score(v: dict[str, Any]) -> tuple[int, float, int]:
        return (
            int(v.get("height") or 0),
            _parse_fps(v.get("frame_rate")),
            int(v.get("bandwidth") or 0),
        )

    # 按高度上限过滤；若该档位下没有任何轨道（极少见），退回全部里最高的
    candidates = videos
    if max_height:
        capped = [v for v in videos if 0 < int(v.get("height") or 0) <= max_height]
        candidates = capped or videos
    video = max(candidates, key=_score)

    audio = None
    if audos := audios:
        audio = sorted(audos, key=lambda a: int(a.get("bandwidth") or 0), reverse=True)[0]

    def _first_url(track: dict[str, Any]) -> str | None:
        url = track.get("baseUrl")
        if url:
            return str(url)
        backups = track.get("backupUrl") or []
        return str(backups[0]) if backups else None

    v_url = _first_url(video)
    a_url = _first_url(audio) if audio else None
    if not v_url:
        raise BilibiliApiError("DASH 视频轨未返回可下载地址")

    fps = _parse_fps(video.get("frame_rate"))
    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    actual_qn = int(video.get("id") or qn)

    # 配了 cookie 却只拿到 ≤480P：几乎都是 cookie 失效（过期 / 粘进了引号等脏字符 /
    # 只剩非登录态字段）。这里显式告警，避免用户对着「已降级」猜原因。
    if cookies and 0 < height <= 480:
        logger.warning(
            "B站 DASH 最高仅 %dp（qn=%s）：cookie 未被识别为登录态（可能已失效或格式有误），"
            "请到「设置 → 下载」重新保存 Cookie",
            height,
            actual_qn,
        )

    return v_url, a_url, actual_qn, fps, width, height


def _stream_to_file(
    *,
    url: str,
    target: Path,
    headers: dict[str, str],
    timeout: int,
    on_progress: Callable[[float, int, int, int | None, float | None], None] | None,
    check_control: Callable[[], None] | None,
    report_ctx: dict[str, Any],
    max_attempts: int = 6,
) -> int:
    """把单个直链断点续传到 target，返回收到的字节数。供 DASH 视频/音频轨复用。"""
    import time

    received = 0
    total = 0
    started = time.time()

    def report(final: bool = False) -> None:
        if not on_progress:
            return
        elapsed = max(time.time() - started, 1e-6)
        speed = int(received / elapsed) if received else 0
        if final:
            on_progress(100.0, received, received or total, None, None)
            return
        percent = (received / total * 100) if total else 0.0
        eta = ((total - received) / speed) if (total and speed) else None
        on_progress(percent, received, total, speed, eta)

    with httpx.Client(timeout=httpx.Timeout(float(timeout), read=float(timeout) * 2.0), follow_redirects=True) as client:
        with target.open("wb") as fh:
            for attempt in range(1, max_attempts + 1):
                h = dict(headers)
                resume_from = received
                if resume_from:
                    h["Range"] = f"bytes={resume_from}-"
                try:
                    with client.stream("GET", url, headers=h) as resp:
                        if resp.status_code == 416:
                            break
                        if resp.status_code not in (200, 206):
                            raise BilibiliApiError(f"下载地址返回 HTTP {resp.status_code}")
                        if resp.status_code == 200 and resume_from:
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
                        raise BilibiliApiError(f"连接提前关闭（收到 {received} / 期望 {total} 字节）")
                    break
                except (httpx.HTTPError, BilibiliApiError) as exc:
                    if check_control is not None:
                        check_control()
                    if attempt >= max_attempts:
                        raise
                    backoff = min(2 ** (attempt - 1), 8)
                    logger.warning("DASH 分轨下载中断（第 %d/%d 次）：%s；%.0fs 后续传", attempt, max_attempts, exc, backoff)
                    time.sleep(backoff)
    return received


def download_dash(
    *,
    bvid: str,
    cid: int,
    target: Path,
    quality: str = QualityCode.ORIGINAL,
    cookies: str | None = None,
    timeout: int = 15,
    on_progress: Callable[[float, int, int, int | None, float | None], None] | None = None,
    check_control: Callable[[], None] | None = None,
    max_attempts: int = 6,
) -> tuple[Path, str, int, float]:
    """下载 DASH 流并用 ffmpeg 合流为单文件 mp4。

    返回 ``(落盘路径, 实际清晰度 code, 字节数, 帧率)``。

    要求 ffmpeg 可用（``config.resolve_ffmpeg()``）；缺失时抛明确异常，
    由调用方降级到渐进流或 yt-dlp。视频轨已为 mp4/h264 容器时以 ``-c copy``
    免重编码合流，速度快且不损画质。
    """
    ffmpeg = config.resolve_ffmpeg()
    if not ffmpeg:
        raise BilibiliApiError(
            "DASH 合流需要 ffmpeg：请在「设置 → 外部工具」配置 ffmpeg 路径后重试；"
            "或取消本任务，将自动降级到 yt-dlp（同样走 DASH）"
        )

    v_url, a_url, qn, fps, _width, _height = resolve_dash(
        bvid=bvid, cid=cid, quality=quality, cookies=cookies, timeout=timeout
    )
    actual_quality = QN_TO_QUALITY.get(qn, QualityCode.ORIGINAL)

    target.parent.mkdir(parents=True, exist_ok=True)
    norm_cookies = normalize_cookie_to_header(cookies)
    base_headers = dict(BASE_HEADERS)
    if norm_cookies:
        base_headers["Cookie"] = norm_cookies

    v_path = target.with_suffix(".video.tmp")
    a_path = target.with_suffix(".audio.tmp")

    try:
        v_size = _stream_to_file(
            url=v_url, target=v_path, headers=base_headers, timeout=timeout,
            on_progress=on_progress, check_control=check_control, report_ctx={}, max_attempts=max_attempts,
        )
        if a_url:
            _stream_to_file(
                url=a_url, target=a_path, headers=base_headers, timeout=timeout,
                on_progress=None, check_control=check_control, report_ctx={}, max_attempts=max_attempts,
            )
        # 合流
        cmd = [ffmpeg, "-y", "-i", str(v_path)]
        if a_url and a_path.exists() and a_path.stat().st_size > 0:
            cmd += ["-i", str(a_path)]
        cmd += ["-c", "copy", "-movflags", "+faststart", str(target)]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout * 6, check=False)
        except subprocess.TimeoutExpired as exc:
            raise BilibiliApiError("ffmpeg 合流超时") from exc
        if proc.returncode != 0:
            stderr = (proc.stderr or "")[-800:]
            raise BilibiliApiError(f"ffmpeg 合流失败：{stderr}")
        if not target.exists() or target.stat().st_size == 0:
            raise BilibiliApiError("ffmpeg 合流后未生成有效文件")
    finally:
        for tmp in (v_path, a_path):
            try:
                if tmp.exists():
                    tmp.unlink()
            except OSError:
                pass

    if on_progress:
        on_progress(100.0, 0, 0, None, None)
    return target, actual_quality, target.stat().st_size, fps


def download_progressive(
    *,
    bvid: str,
    cid: int,
    target: Path,
    quality: str = QualityCode.ORIGINAL,
    cookies: str | None = None,
    timeout: int = 15,
    on_progress: Callable[[float, int, int, int | None, float | None], None] | None = None,
    check_control: Callable[[], None] | None = None,
    max_attempts: int = 6,
) -> tuple[Path, str, int]:
    """下载渐进式 MP4，支持**断点续传**。

    B站 CDN 会在长连接传输中途主动断开（实测 51.9MB 的文件在 22MB 处被拒绝），
    因此这里按 HTTP Range 续传：连接中断后从已收到的字节位置重新请求，
    直到文件完整或重试次数耗尽。每次重试都会重新解析直链（CDN 地址带时效签名）。

    返回 `(落盘路径, 实际清晰度 code, 字节数)`。
    """
    import time

    url, qn, declared_size = resolve_play_url(
        bvid=bvid, cid=cid, quality=quality, cookies=cookies, timeout=timeout
    )
    actual_quality = QN_TO_QUALITY.get(qn, QualityCode.ORIGINAL)
    target.parent.mkdir(parents=True, exist_ok=True)

    base_headers = dict(BASE_HEADERS)
    norm_cookies = normalize_cookie_to_header(cookies)
    if norm_cookies:
        base_headers["Cookie"] = norm_cookies

    received = 0
    total = declared_size or 0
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

    # 下载用较大的超时：connect 用 timeout，read 给 2 倍（CDN 长连接读数据较慢）
    with httpx.Client(
        timeout=httpx.Timeout(float(timeout), read=float(timeout) * 2.0),
        follow_redirects=True,
    ) as client:
        with target.open("wb") as fh:
            for attempt in range(1, max_attempts + 1):
                headers = dict(base_headers)
                resume_from = received
                if resume_from:
                    headers["Range"] = f"bytes={resume_from}-"

                try:
                    with client.stream("GET", url, headers=headers) as resp:
                        if resp.status_code == 416:
                            # 已下载完毕（或断点越界）
                            break
                        if resp.status_code not in (200, 206):
                            raise BilibiliApiError(f"下载地址返回 HTTP {resp.status_code}")

                        if resp.status_code == 200 and resume_from:
                            # 服务端忽略了 Range：只能从头再来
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

                    # 正常读完
                    if total and received < total:
                        raise BilibiliApiError(
                            f"连接提前关闭（收到 {received} / 期望 {total} 字节）"
                        )
                    break
                except (httpx.HTTPError, BilibiliApiError) as exc:
                    last_error = exc
                    if check_control is not None:
                        check_control()  # 取消/暂停优先于重试
                    if attempt >= max_attempts:
                        break
                    backoff = min(2 ** (attempt - 1), 8)
                    logger.warning(
                        "下载中断（第 %d/%d 次，已收到 %.1f MB）：%s；%.0fs 后从断点续传",
                        attempt, max_attempts, received / 1048576, exc, backoff,
                    )
                    time.sleep(backoff)
                    # 重新解析直链：CDN 地址带时效签名，长时间重试后可能已失效
                    try:
                        url, _, _ = resolve_play_url(
                            bvid=bvid, cid=cid, quality=quality, cookies=cookies, timeout=timeout
                        )
                    except Exception:  # noqa: BLE001 - 重解析失败则继续用旧地址尝试
                        logger.debug("重新解析直链失败，沿用旧地址", exc_info=True)

    if total and received < total:
        raise BilibiliApiError(
            f"下载未完成：已获取 {received / 1048576:.1f} MB / 共 {total / 1048576:.1f} MB"
            f"（网络中断且续传失败，最后错误：{last_error}）"
        )
    if received == 0:
        raise BilibiliApiError(f"下载失败：未获取到任何数据（最后错误：{last_error}）")

    report(final=True)
    return target, actual_quality, received


def is_available(*, timeout: int = 8) -> bool:
    """轻量探测原生接口是否可用（用于工具/设置页展示）。"""
    try:
        with BilibiliApiClient(timeout=timeout) as client:
            client.view("BV1GJ411x7h7")
        return True
    except Exception:  # noqa: BLE001 - 探测失败一律视为不可用
        return False


__all__ = [
    "BilibiliApiClient",
    "BilibiliApiError",
    "BilibiliApiParser",
    "QN_TO_QUALITY",
    "QUALITY_TO_QN",
    "download_dash",
    "download_progressive",
    "is_available",
    "resolve_dash",
    "resolve_play_url",
]
