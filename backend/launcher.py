"""桌面启动器（PyInstaller 打包入口）。

双击 exe 后依次完成：

1. 把工作目录切到 exe 所在位置（相对路径、中文路径下的子进程调用都依赖它）
2. **单实例检测**：若本程序已在运行，直接把浏览器指向已有实例并退出
3. **端口避让**：默认 8788（不用 8000，酷狗会占），被其他程序占用时向后顺延，
   避免「打不开」
4. 启动后端（uvicorn，进程内运行），并延迟打开浏览器
5. 出错时保留窗口并打印原因，避免双击后一闪而过

开发态同样可用：``python -m launcher``（在 backend 目录下）。
"""

from __future__ import annotations

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from app.core.netport import SocketInUseError, is_bind_conflict, pick_port

APP_TITLE = "创作者多功能工作台"
#: 与 ``app/core/config.py`` 的 ``port`` 默认值保持一致。
#: 这里单独定义而不 import config：启动器必须在第三方依赖（pydantic 等）
#: 可用之前就能选出端口，否则「依赖缺失」会表现成「程序没反应」。
DEFAULT_PORT = 8788
PORT_SCAN_LIMIT = 30


# ---------------------------------------------------------------------------
# 控制台与目录
# ---------------------------------------------------------------------------


def _prepare_console() -> None:
    """让 Windows 控制台正确显示中文，并统一标题。"""
    if os.name != "nt":
        return
    try:
        os.system("chcp 65001 >nul 2>&1")
    except OSError:
        pass
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        except (AttributeError, ValueError):
            pass
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(f"{APP_TITLE}  ·  启动中…")
    except Exception:  # noqa: BLE001 - 控制台标题失败不影响启动
        pass


def _runtime_dir() -> Path:
    """可写根目录：冻结态为 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    # 开发态：backend/launcher.py -> 项目根
    return Path(__file__).resolve().parent.parent


def _set_title(text: str) -> None:
    if os.name != "nt":
        return
    try:
        import ctypes

        ctypes.windll.kernel32.SetConsoleTitleW(text)
    except Exception:  # noqa: BLE001
        pass


# ---------------------------------------------------------------------------
# 端口与浏览器
# ---------------------------------------------------------------------------


def _open_browser_later(url: str, delay: float = 1.6) -> None:
    def worker() -> None:
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 - 打不开浏览器时用户可手动复制地址
            pass

    threading.Thread(target=worker, daemon=True).start()


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------


def main() -> int:
    _prepare_console()

    runtime = _runtime_dir()
    os.chdir(runtime)
    # 让子进程（ffmpeg / node / npm）以及相对路径资源都稳定落在可写目录
    os.environ.setdefault("PYTHONUTF8", "1")

    preferred = DEFAULT_PORT
    raw_port = os.environ.get("WORKTABLE_PORT", "").strip()
    if raw_port.isdigit():
        preferred = int(raw_port)

    print("=" * 62)
    print(f"  {APP_TITLE}")
    print("=" * 62)
    print(f"  程序目录：{runtime}")

    try:
        port, already_running = pick_port(preferred, limit=PORT_SCAN_LIMIT)
    except SocketInUseError as exc:
        print(f"\n[启动失败] {exc}")
        input("\n按回车键退出…")
        return 1

    url = f"http://127.0.0.1:{port}"
    os.environ["WORKTABLE_PORT"] = str(port)

    if already_running:
        print(f"\n  检测到程序已在运行：{url}")
        print("  正在打开浏览器，无需重复启动。")
        _open_browser_later(url, delay=0.4)
        time.sleep(1.5)
        return 0

    if port != preferred:
        print(f"  端口 {preferred} 已被其他程序占用，改用 {port}")

    print(f"  访问地址：{url}")
    print(f"  接口文档：{url}/docs")
    print("  关闭本窗口即退出程序")
    print("-" * 62)

    try:
        import uvicorn

        from app.main import app as fastapi_app
    except Exception:  # noqa: BLE001 - 依赖缺失时给出可读提示
        import traceback

        print("\n[启动失败] 加载后端模块时出错：\n")
        traceback.print_exc()
        input("\n按回车键退出…")
        return 1

    _set_title(f"{APP_TITLE}  ·  {url}")
    _open_browser_later(url)

    try:
        uvicorn.run(
            fastapi_app,
            host="127.0.0.1",
            port=port,
            log_level="info",
            access_log=False,
        )
    except KeyboardInterrupt:
        pass
    except OSError as exc:
        if not is_bind_conflict(exc):
            raise
        print(f"\n[启动失败] 端口 {port} 绑定失败：{exc}")
        print("  该端口刚被其他程序抢占，或已被安全软件拦截。")
        print("  可设置环境变量 WORKTABLE_PORT 指定其他端口后重试。")
        input("\n按回车键退出…")
        return 1
    except Exception:  # noqa: BLE001
        import traceback

        print("\n[运行异常] 服务已中断：\n")
        traceback.print_exc()
        input("\n按回车键退出…")
        return 1
    finally:
        _set_title(f"{APP_TITLE}  ·  已退出")

    print("\n服务已停止。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
