"""业务异常与全局异常处理。

约定：路由与 service 只抛 `AppError`，由 `register_exception_handlers` 统一
转换成 docs/API.md 1.1 定义的响应体。
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.constants import ERROR_MESSAGES, ErrorCode, http_status_for

logger = logging.getLogger(__name__)


class AppError(Exception):
    """带业务码的受控异常。"""

    def __init__(
        self,
        code: int,
        message: str | None = None,
        *,
        data: Any = None,
        detail: str | None = None,
    ) -> None:
        self.code = code
        self.message = message or ERROR_MESSAGES.get(code, "操作失败")
        self.data = data
        self.detail = detail  # 仅写日志，不返回给前端
        super().__init__(self.message)

    @property
    def http_status(self) -> int:
        return http_status_for(self.code)


# ---------------- 便捷构造器 ----------------

def validation_error(message: str = "参数校验失败") -> AppError:
    return AppError(ErrorCode.VALIDATION_ERROR, message)


def not_found(message: str = "请求的资源不存在") -> AppError:
    return AppError(ErrorCode.NOT_FOUND, message)


def conflict(message: str = "资源已存在，操作冲突") -> AppError:
    return AppError(ErrorCode.CONFLICT, message)


def invalid_path(message: str = "路径不存在或不可读") -> AppError:
    return AppError(ErrorCode.INVALID_PATH, message)


def material_not_found(message: str = "素材不存在或已被删除") -> AppError:
    return AppError(ErrorCode.MATERIAL_NOT_FOUND, message)


def category_not_found(message: str = "分类不存在") -> AppError:
    return AppError(ErrorCode.CATEGORY_NOT_FOUND, message)


def file_missing(path: str | None = None) -> AppError:
    msg = "素材文件已丢失" + (f"：{path}" if path else "")
    return AppError(ErrorCode.FILE_MISSING, msg)


def tool_unavailable(missing: list[str]) -> AppError:
    deps = "、".join(missing) if missing else "必要依赖"
    return AppError(
        ErrorCode.TOOL_UNAVAILABLE,
        f"该工具不可用：缺少 {deps}，请在「设置」中配置路径",
    )


def path_not_writable(path: str) -> AppError:
    return AppError(ErrorCode.PATH_NOT_WRITABLE, f"路径不可写：{path}")


def invalid_task_state(current: str, action: str) -> AppError:
    return AppError(
        ErrorCode.INVALID_TASK_STATE,
        f"当前任务状态（{current}）不支持该操作：{action}",
    )


# ---------------- 异常处理器 ----------------

def _body(code: int, message: str, request_id: str, data: Any = None) -> dict[str, Any]:
    return {"code": code, "message": message, "data": data, "request_id": request_id}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        log = logger.warning if exc.http_status < 500 else logger.error
        log(
            "AppError code=%s msg=%s path=%s request_id=%s detail=%s",
            exc.code, exc.message, request.url.path, request_id, exc.detail,
        )
        return JSONResponse(
            status_code=exc.http_status,
            content=_body(exc.code, exc.message, request_id, exc.data),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []) if x != "body")
        msg = first.get("msg", "参数不合法")
        message = f"参数校验失败：{loc} {msg}" if loc else f"参数校验失败：{msg}"
        logger.warning("ValidationError path=%s request_id=%s errors=%s", request.url.path, request_id, exc.errors())
        return JSONResponse(
            status_code=422,
            content=_body(ErrorCode.VALIDATION_ERROR, message, request_id),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        mapping = {
            status.HTTP_404_NOT_FOUND: (ErrorCode.NOT_FOUND, "接口不存在"),
            status.HTTP_405_METHOD_NOT_ALLOWED: (ErrorCode.VALIDATION_ERROR, "请求方法不被允许"),
        }
        code, message = mapping.get(exc.status_code, (ErrorCode.INTERNAL_ERROR, str(exc.detail)))
        return JSONResponse(
            status_code=exc.status_code,
            content=_body(code, message, request_id),
        )

    @app.exception_handler(Exception)
    async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", "-")
        logger.exception("Unhandled error path=%s request_id=%s", request.url.path, request_id)
        return JSONResponse(
            status_code=500,
            content=_body(ErrorCode.INTERNAL_ERROR, ERROR_MESSAGES[ErrorCode.INTERNAL_ERROR], request_id),
        )
