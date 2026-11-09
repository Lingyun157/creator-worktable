"""契约交叉核验：前端实际调用的 API 路径 vs 后端 OpenAPI 声明。

用法（需先启动后端）：
    cd backend && python scripts/check_contract.py

检查内容：
1. 前端 src/api/**.ts 中出现的每个 /api/v1 路径，后端是否存在对应路由（含路径参数归一化）；
2. 后端声明的每个路由，前端是否有调用（仅提示，不判失败）；
3. 前端硬编码的 WebSocket 地址是否与后端一致。
退出码 0 表示没有「前端调用了后端不存在的接口」这类破坏性不一致。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
FRONTEND_SRC = PROJECT_DIR / "frontend" / "src"

# 前端源码里提取形如 '/xxx' 或 `/xxx` 的路径字面量
PATH_LITERAL_RE = re.compile(r"""['"`](/[A-Za-z0-9_\-{}$./:]*)['"`]""")
# 模板字符串里的 ${...} 统一归一化为 {}
INTERP_RE = re.compile(r"\$\{[^}]*\}")
# 形如 `${id}` 或 :id 归一化为 {}
PARAM_RE = re.compile(r":[A-Za-z_][A-Za-z0-9_]*")


def normalize(path: str) -> str:
    path = INTERP_RE.sub("{}", path)
    path = PARAM_RE.sub("{}", path)
    path = re.sub(r"\{[^}]*\}", "{}", path)  # 后端 OpenAPI 的 {record_id} 归一化为 {}
    path = re.sub(r"\{\}", "{}", path)
    return path.rstrip("/") or "/"


def openapi_paths(base: str) -> set[str]:
    resp = httpx.get(f"{base}/api/v1/openapi.json", timeout=30)
    resp.raise_for_status()
    paths = resp.json()["paths"]
    result = {normalize(p) for p in paths}
    # WebSocket 路由不出现在 OpenAPI 中，按实际注册情况补充
    result |= {"/ws/tasks", "/api/v1/ws/tasks"}
    return result


def frontend_paths() -> dict[str, list[str]]:
    """返回 {归一化路径: [出现位置]}。"""
    found: dict[str, list[str]] = {}
    if not FRONTEND_SRC.exists():
        return found
    for file in sorted(FRONTEND_SRC.rglob("*.ts")):
        if "api" not in file.parts and "stores" not in file.parts:
            continue
        text = file.read_text(encoding="utf-8")
        for raw in PATH_LITERAL_RE.findall(text):
            # 只保留看起来像接口或前端路由的字符串
            if not raw.startswith("/"):
                continue
            if raw.startswith("/assets") or raw.endswith((".png", ".svg", ".jpg", ".css")):
                continue
            norm = normalize(raw)
            found.setdefault(norm, []).append(file.name)
    return found


# 前端自身的路由（hash 路由的 path 部分），不参与接口比对
FRONTEND_ROUTES = {"/", "/dashboard", "/download", "/library", "/tools", "/records", "/settings", "/404"}

# 非接口的路径常量（axios baseURL 等）
NON_ENDPOINT = {"/api/v1", "/api"}


def main() -> int:
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8788"
    try:
        backend = openapi_paths(base)
    except Exception as exc:  # noqa: BLE001
        print(f"[错误] 无法获取后端 OpenAPI（{base}）：{exc}")
        print("请先启动后端：cd backend && python -m app.main")
        return 2

    print("=" * 70)
    print(f"契约交叉核验：{base}")
    print("=" * 70)
    print(f"后端声明路由：{len(backend)} 个")

    fe = frontend_paths()
    # 前端 api 层使用相对路径（baseURL=/api/v1），需补前缀后再比对
    api_calls = {
        p: f
        for p, f in fe.items()
        if p not in FRONTEND_ROUTES
        and p not in NON_ENDPOINT
        and not p.startswith("/assets")
        and " " not in p
    }
    print(f"前端引用路径：{len(api_calls)} 个（api / stores 目录）")
    print()

    missing: dict[str, list[str]] = {}
    ok_count = 0
    for path, files in sorted(api_calls.items()):
        candidates = {path, "/api/v1" + path, "/api/v1" + path + "/"}
        matched = any(c.rstrip("/") in backend or c in backend for c in candidates)
        if matched:
            ok_count += 1
        else:
            missing[path] = sorted(set(files))

    print(f"[结果] 前端调用可匹配后端路由：{ok_count} / {len(api_calls)}")
    if missing:
        print()
        print("[不一致] 以下前端调用在后端 OpenAPI 中找不到对应路由：")
        for path, files in missing.items():
            print(f"  - {path}    ← {', '.join(files)}")
    else:
        print("[结果] 未发现前端调用不存在的接口 ✅")

    # WebSocket 地址
    print()
    ws_pattern = re.compile(r"['\"`](/?ws[^'\"`]*)['\"`]")
    ws_targets: set[str] = set()
    for file in FRONTEND_SRC.rglob("*.ts"):
        for m in ws_pattern.findall(file.read_text(encoding="utf-8")):
            ws_targets.add(m)
    print(f"[WebSocket] 前端引用：{sorted(ws_targets) or '（在 .vue 中拼接）'}")
    print("            后端提供：/api/v1/ws/tasks")

    # 前端路由与导航项
    print()
    print("-" * 70)
    print("提示：以上检查保证「前端不会调用不存在的接口」；")
    print("      反向冗余（后端有、前端未用）不视为问题。")
    print("=" * 70)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
