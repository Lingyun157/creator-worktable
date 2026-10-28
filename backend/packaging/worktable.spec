# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（onedir 目录版）。

构建（在 backend 目录下执行）::

    python -m PyInstaller packaging/worktable.spec --noconfirm --clean

产物::

    dist/CreatorWorktable/CreatorWorktable.exe   ← 双击即用
    dist/CreatorWorktable/_internal/             ← 运行时、前端、内置资源

选择 onedir 而非 onefile 的原因：本项目需携带 ffmpeg/ffprobe（约 190MB），
单文件模式每次启动都要把整个包解压到临时目录，首次启动常需 20~40 秒，
且临时解包行为极易被安全软件判定为可疑。
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()          # backend/packaging
BACKEND_DIR = SPEC_DIR.parent                # backend
ROOT_DIR = BACKEND_DIR.parent                # 项目根

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
AGENT_DIR = BACKEND_DIR / "app" / "services" / "agent"

# ---------------------------------------------------------------------------
# 随包资源
# ---------------------------------------------------------------------------
datas = []

# 前端构建产物 -> <bundle>/web（见 app/core/paths.py:frontend_dist）
if FRONTEND_DIST.is_dir():
    datas.append((str(FRONTEND_DIST), "web"))
else:
    print("[spec][WARN] 未找到 frontend/dist，打包后将只有接口没有界面。请先执行 npm run build")

# 内置知识库（Agent 的 RAG 检索语料）
knowledge_dir = AGENT_DIR / "knowledge"
if knowledge_dir.is_dir():
    datas.append((str(knowledge_dir), "app/services/agent/knowledge"))

# Remotion 工程模板：只带源码与配置，node_modules 由首次使用时 npm install 生成
templates_dir = AGENT_DIR / "templates"
if templates_dir.is_dir():
    for item in sorted(templates_dir.rglob("*")):
        if not item.is_file():
            continue
        if "node_modules" in item.parts:
            continue
        rel_parent = item.parent.relative_to(BACKEND_DIR).as_posix()
        datas.append((str(item), rel_parent))

# ---------------------------------------------------------------------------
# 隐式导入
# ---------------------------------------------------------------------------
# app 包内存在大量「路由/服务按需导入」，静态分析容易漏，整体收集最稳
hiddenimports = collect_submodules("app")

hiddenimports += [
    # uvicorn 通过字符串动态加载 loop / 协议 / lifespan 实现
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.http.h11_impl",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.protocols.websockets.websockets_impl",
    "uvicorn.protocols.websockets.wsproto_impl",
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    # anyio 的 asyncio 后端按平台动态选取
    "anyio._backends._asyncio",
    # 数据库驱动（SQLAlchemy 用 dialect 字符串加载）
    "sqlalchemy.dialects.sqlite",
    "sqlalchemy.dialects.sqlite.aiosqlite",
    "aiosqlite",
    # 表单解析
    "multipart",
    # Celery 在 Redis 可用时才启用，保留完整能力
    "celery.app.task",
    "celery.backends.redis",
    "kombu.transport.redis",
]

# ---------------------------------------------------------------------------
# 排除项：明显用不到的重型库，能省下数百 MB。
#
# 这里必须写得足够狠：构建机的 Python 环境未必干净（本机就有一个装了
# torch / pandas / faiss 的 conda 环境，曾在 spec 写漏时把产物撑到 4.1 GB）。
# 判定标准是「运行期真的不会被 import」，而不是「看起来用不上」。
# ---------------------------------------------------------------------------
excludes = [
    # GUI / 交互式环境
    "tkinter",
    "IPython",
    "notebook",
    "jupyter",
    "PyQt5",
    "PyQt6",
    "PySide2",
    "PySide6",
    # 科学计算与数据栈（本项目只用标准库 + Pillow）
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "matplotlib",
    "sklearn",
    "numba",
    "llvmlite",
    "faiss",
    "faiss_cpu",
    # 深度学习
    "torch",
    "torchvision",
    "torchaudio",
    "tensorflow",
    "onnxruntime",
    "transformers",
    "ctranslate2",
    "faster_whisper",
    "whisper",
    # 音视频处理的 Python 绑定：一律走 bin/ffmpeg.exe，不依赖这些库
    "av",
    "cv2",
    "imageio",
    "imageio_ffmpeg",
    "moviepy",
    # yt-dlp 只以 bin/yt-dlp.exe 形式分发。
    # 代码里 `import yt_dlp` 位于冻结态不会执行的分支，静态分析仍会收集它，
    # 并顺带拖进 requests / urllib3 / curl_cffi 等一串依赖，故整体排除。
    "yt_dlp",
    # 测试与开发工具
    "pytest",
    "_pytest",
    "coverage",
    # 浏览器自动化：构建机的 conda 环境装了 playwright（自带百兆浏览器驱动），
    # 会被连带收集进产物；本项目所有浏览器操作只发生在渲染链路的 node 侧。
    "playwright",
    "playwright_stealth",
    "pyppeteer",
    "selenium",
    # RPC / 数据库驱动：只用 SQLite
    "grpc",
    "grpc_tools",
    "google",
    "googleapiclient",
    "MySQLdb",
    "pymysql",
    "mysql",
    "psycopg2",
    # pywin32 的 GUI 组件（Pythonwin IDE）与 COM 封装，服务端逻辑用不到
    "Pythonwin",
    "pywin",
    "win32com",
    "win32ui",
    "win32print",
    "win32clipboard",
]

block_cipher = None

a = Analysis(
    [str(BACKEND_DIR / "launcher.py")],
    pathex=[str(BACKEND_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="CreatorWorktable",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,          # 保留控制台：用户能看到进度/报错，关窗口即退出
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(SPEC_DIR / "worktable.ico") if (SPEC_DIR / "worktable.ico").exists() else None,
    version=str(SPEC_DIR / "worktable_version.txt")
    if (SPEC_DIR / "worktable_version.txt").exists()
    else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="CreatorWorktable",
)
