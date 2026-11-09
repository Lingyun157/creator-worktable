"""端口挑选与「是否已有本程序在跑」的探测。

`launcher.py` 与 `app.main` 共用这一份实现，避免两处各写一套导致行为不一致。

为什么必须实测 bind 而不能只看监听表：
    Windows 上，别的程序监听了 ``0.0.0.0:PORT``（例如酷狗音乐的 kgservice
    会占 8000），此时再去绑 ``127.0.0.1:PORT`` 并不会报「地址已被使用」
    （WSAEADDRINUSE / 10048），而是报 **WSAEACCES / 10013**——
    「以一种访问权限不允许的方式做了一个访问套接字的尝试」。
    所以「能不能用」只能靠真正 bind 一次来判断。
"""

from __future__ import annotations

import json
import socket
import urllib.request

__all__ = [
    "SCAN_LIMIT",
    "SocketInUseError",
    "is_same_app",
    "pick_port",
    "port_available",
]

#: 首选端口被占用时，向后顺延多少个端口
SCAN_LIMIT = 30

#: 判定「端口被占用」的错误码：Windows WinError + POSIX errno
BIND_CONFLICT_CODES = frozenset({10013, 10048, 98})

#: 用哪个接口判断端口上跑的就是本程序
UPTIME_PATH = "/api/v1/system/uptime"


class SocketInUseError(RuntimeError):
    """连续顺延多个端口后仍无法绑定。"""


def port_available(port: int, host: str = "127.0.0.1") -> bool:
    """该端口能否被本程序绑定（实绑一次后立即释放）。

    这里**刻意不做任何 SETSOCKOPT**，与 uvicorn 创建监听 socket 的方式保持
    一致，因为要回答的问题就是「uvicorn 能不能绑上」。

    为什么不用另外两种探法：

    * ``connect_ex`` 连一下：对方 accept 队列塞满时连接会被拒绝，反而误判成
      端口空闲；而且它测的是「有没有人应答」，不是「我能不能绑」。
    * ``SO_EXCLUSIVEADDRUSE``：Windows 仍认为 ``0.0.0.0:P`` 与
      ``127.0.0.1:P`` 是不同地址，设了独占也能绑上具体地址，同样测不出来。

    实测结论（本机 Windows）：当别的程序用独占方式监听 ``0.0.0.0:P``
    （Chromium 系程序如酷狗都会这么做），本函数返回 ``False``——正是
    用户之前拿到 WinError 10013 的那一类端口，能被正确识别并顺延。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def is_same_app(port: int, host: str = "127.0.0.1", timeout: float = 1.2) -> bool:
    """端口上是否已经跑着本程序（靠 uptime 接口的结构特征识别）。"""
    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}{UPTIME_PATH}", timeout=timeout
        ) as resp:
            if resp.status != 200:
                return False
            payload = json.loads(resp.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - 连不上就是没跑
        return False
    return isinstance(payload, dict) and "uptime" in payload


def pick_port(
    preferred: int,
    *,
    host: str = "127.0.0.1",
    limit: int = SCAN_LIMIT,
    exclude: frozenset[int] | set[int] = frozenset(),
) -> tuple[int, bool]:
    """挑选可用端口。

    Args:
        preferred: 首选端口。
        limit: 顺延探测的端口个数。
        exclude: 需要跳过的端口（例如刚绑定失败过的）。

    Returns:
        ``(端口, 是否命中已在运行的同类实例)``。命中实例时端口即该实例端口。

    Raises:
        SocketInUseError: 顺延范围内全部不可用。
    """
    for offset in range(limit):
        port = preferred + offset
        if port > 65535:
            break
        if port in exclude:
            continue
        if port_available(port, host=host):
            # 端口空闲：不可能同时跑着本程序的实例
            return port, False
        # 已被占用：只有「是本程序的另一个实例」才值得直接复用
        if is_same_app(port, host=host):
            return port, True

    raise SocketInUseError(
        f"从 {preferred} 起连续 {limit} 个端口均被其他程序占用，无法启动。"
        f"请关闭占用端口的程序，或设置环境变量 WORKTABLE_PORT 指定其他端口。"
    )


def is_bind_conflict(exc: BaseException) -> bool:
    """判断异常是否属于「端口被占用 / 无权绑定」。"""
    winerror = getattr(exc, "winerror", None)
    if winerror is not None and winerror in BIND_CONFLICT_CODES:
        return True
    return getattr(exc, "errno", None) in BIND_CONFLICT_CODES
