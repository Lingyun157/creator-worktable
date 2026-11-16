"""FastAPI 应用入口。

启动：`python -m app.main` 或 `uvicorn app.main:app --reload`
文档：http://127.0.0.1:8788/docs（端口见 `app/core/config.py` 的 `port`）
"""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api.v1 import api_router
from app.api.v1.music import music_path
from app.api.v1.skin import custom_skin_path
from app.core.config import config
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.db.session import dispose_engine, init_db
from app.tasks import broker
from app.tasks.events import bus

logger = logging.getLogger(__name__)

STARTED_AT = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("=== %s v%s 启动中 ===", config.app_name, config.version)

    # 数据层
    init_db()

    # 任务执行引擎
    mode = broker.resolve_mode()
    logger.info("任务执行引擎：%s", mode)

    # WebSocket 事件总线：Celery 模式下经 Redis 跨进程转发
    bus.bind_loop(asyncio.get_running_loop())
    if mode == "celery":
        client = broker.redis_client()
        if client is not None:
            try:
                import redis.asyncio as aioredis

                async_client = aioredis.from_url(config.redis_url, decode_responses=True)
                bus.enable_redis(async_client)
                await bus.start_redis_listener()
            except Exception:  # noqa: BLE001 - 事件转发失败不影响任务执行
                logger.warning("Redis 事件转发初始化失败，仅支持进程内进度推送", exc_info=True)

    logger.info("服务就绪：http://%s:%s/docs", config.host, config.port)
    try:
        yield
    finally:
        await bus.stop_redis_listener()
        broker.shutdown_executor(wait=False)
        dispose_engine()
        logger.info("=== 服务已停止 ===")


app = FastAPI(
    title="创作者多功能工作台 API",
    description=(
        "面向 B站/抖音创作者的轻量化本地创作工作台后端。\n\n"
        "接口契约见 `docs/API.md`。所有业务接口统一返回 "
        "`{code, message, data, request_id}` 结构。"
    ),
    version=config.version,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/api/v1/openapi.json",
)

# 本地桌面应用：仅监听回环地址，无需严格 CORS，但保留 Vite 开发态端口
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        # 实际监听端口在启动时才能确定（可能顺延），故此处按配置值兜底；
        # 同源请求本来就不需要 CORS，跨源只会来自 Vite（5173，已单列）。
        f"http://{config.host}:{config.port}",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-Id"],
)


class RequestContextMiddleware:
    """原始 ASGI 中间件：仅注入响应头、body 原样透传。

    不使用 `@app.middleware("http")`（Starlette 的 BaseHTTPMiddleware），
    因为它会对已声明 Content-Length 的流式/文件响应（素材缩略图、文件下载等
    StreamingResponse）重新缓冲并以分块方式转发 body，触发
    `RuntimeError: Response content longer than Content-Length`。
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        request.state.request_id = request_id
        path = request.url.path
        method = request.method
        started = time.perf_counter()
        status_code = 500

        async def send_wrapper(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message.get("status", 500)
                headers = list(message.get("headers", []))
                # x-request-id 由中间件统一注入，先剥掉响应里可能已有的同名头；
                # cache-control 则保留端点自己设置的值（如 index.html 的 no-cache），
                # 只有端点没设置时才按路径补默认值，避免把入口 HTML 的禁缓存头删掉。
                headers = [(k, v) for (k, v) in headers if k.lower() != b"x-request-id"]
                has_cache_control = any(k.lower() == b"cache-control" for k, _ in headers)
                headers.append((b"x-request-id", request_id.encode()))
                # API 响应禁止浏览器缓存：设置（如主题）变更后必须立即对后续请求生效，
                # 否则页面刷新可能读到启发式缓存的旧值
                if path.startswith("/api/") and not has_cache_control:
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, send_wrapper)

        elapsed = (time.perf_counter() - started) * 1000
        if not path.startswith(("/docs", "/redoc", "/api/v1/openapi.json")):
            logger.debug("%s %s -> %s (%.0fms)", method, path, status_code, elapsed)


app.add_middleware(RequestContextMiddleware)


register_exception_handlers(app)
app.include_router(api_router, prefix="/api/v1")


@app.get("/api/v1/system/uptime", include_in_schema=False)
async def uptime() -> dict:
    return {"uptime": round(time.time() - STARTED_AT, 1)}


# --------------------------------------------------------------------------
# 背景音乐（用户自行往 音乐/ 里丢文件，无需导入）
# --------------------------------------------------------------------------

# 必须挂在下面的 SPA catch-all **之前**：Starlette 按注册顺序匹配，
# 后注册的 Mount 永远轮不到，请求会被 `/{full_path:path}` 直接吞掉。
_music_dir = music_path()
app.mount("/music", StaticFiles(directory=str(_music_dir)), name="music")

# 自定义皮肤素材：同样必须排在 SPA catch-all 之前。指向项目根「自定义皮肤/」，
# 而不是 frontend/dist —— 用户随时上传或手工丢图都立即生效，不需要重新构建前端。
_skin_dir = custom_skin_path()
app.mount("/skin-assets", StaticFiles(directory=str(_skin_dir)), name="skin-assets")


# --------------------------------------------------------------------------
# 前端静态资源（Vue3 构建产物）
# --------------------------------------------------------------------------

_dist = config.frontend_dist
_assets_dir = _dist / "assets"
if _dist.exists():
    # assets 子目录缺失时 StaticFiles 会在 import 阶段抛 RuntimeError，
    # 导致整个后端无法启动（例如 dist 残留但未构建成功）。这里降级为跳过挂载。
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="assets")
    else:
        logger.warning("前端 assets 目录不存在（%s），跳过静态资源挂载", _assets_dir)

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon():
        icon = _dist / "favicon.ico"
        if icon.exists():
            return FileResponse(icon)
        # 注意：204 必须带**空 body**。JSONResponse(204, content=None) 会写出 b"null"，
        # 而 Starlette 又不会给 204 设置 Content-Length，uvicorn 认为期望长度是 0，
        # 于是每次请求 favicon 都会抛
        # `RuntimeError: Response content longer than Content-Length`（浏览器每次开页都会触发）。
        return Response(status_code=204)

    def _index_response() -> FileResponse:
        """index.html 必须禁缓存：它是前端 chunk 引用的入口。

        浏览器（尤其 Chrome）对没有缓存头的 HTML 做启发式缓存，重新打开或普通
        刷新时可能继续用旧的 index.html、引用旧 hash 的 JS/CSS —— 表现就是
        「代码明明改了、dist 也是新的，但页面还是旧样子」。带 hash 的 /assets/*
        仍由 StaticFiles 长缓存，只有入口 HTML 每次回源校验。
        """
        return FileResponse(
            _dist / "index.html",
            headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
        )

    @app.get("/", include_in_schema=False)
    async def index():
        return _index_response()

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        """前端路由回退：非 /api 路径一律返回 index.html。"""
        if full_path.startswith(("api/", "docs", "redoc")):
            return JSONResponse(status_code=404, content={"code": 10002, "message": "接口不存在", "data": None})
        candidate = _dist / full_path
        if candidate.is_file():
            return FileResponse(candidate)
        return _index_response()
else:
    @app.get("/", include_in_schema=False)
    async def index_placeholder() -> dict:
        return {
            "code": 0,
            "message": "ok",
            "data": {
                "hint": "前端尚未构建。请在 frontend 目录执行 npm install && npm run build，或使用 npm run dev 开发。",
                "docs": "/docs",
                "api_prefix": "/api/v1",
                "frontend_dist": str(_dist),
            },
            "request_id": "-",
        }


def main() -> None:
    """命令行启动入口（`python -m app.main`）。

    端口策略：优先 `config.port`（默认 8788），被占用则向后顺延，
    顺延范围内都不可用时报可读错误而不是抛 WinError 10013。
    """
    import socket as _socket

    import uvicorn

    from app.core.netport import SocketInUseError, is_bind_conflict, pick_port

    preferred = config.port
    excluded: set[int] = set()

    while True:
        try:
            port, already_running = pick_port(
                preferred, host=config.host, exclude=excluded
            )
        except SocketInUseError as exc:
            raise SystemExit(f"\n[启动失败] {exc}") from exc

        origin = f"http://{config.host}:{port}"
        if already_running:
            print(f"服务已在运行：{origin}")
            return

        if port != preferred:
            print(f"端口 {preferred} 已被其他程序占用，改用 {port}")
        os.environ["WORKTABLE_PORT"] = str(port)
        # 让 lifespan 日志等后续读取配置的地方拿到**实际**端口，而不是配置默认值
        try:
            config.port = port
        except (ValueError, TypeError):  # 配置对象被设为不可变时忽略
            pass
        print(f"访问地址：{origin}")
        print(f"接口文档：{origin}/docs")

        log_level = "debug" if config.debug else "info"
        sock: _socket.socket | None = None
        try:
            if config.debug:
                # reload 模式必须传 import 字符串，无法预绑 socket
                uvicorn.run(
                    "app.main:app",
                    host=config.host,
                    port=port,
                    reload=True,
                    log_level=log_level,
                )
                return

            # 自己完成 bind/listen：端口冲突时能拿到准确的 OSError 并顺延，
            # 而不是让 uvicorn 打一行 ERROR 后 sys.exit(1)（退出码无法区分原因）。
            sock = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
            try:
                sock.bind((config.host, port))
                sock.listen(2048)
            except OSError:
                sock.close()
                raise

            uvicorn.Server(
                uvicorn.Config(app, host=config.host, port=port, log_level=log_level)
            ).run(sockets=[sock])
            return
        except OSError as exc:
            if not is_bind_conflict(exc):
                raise
            excluded.add(port)
            print(f"端口 {port} 绑定失败（{exc}），尝试下一个端口…")
        finally:
            if sock is not None:
                sock.close()


if __name__ == "__main__":
    main()
