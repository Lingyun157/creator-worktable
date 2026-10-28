"""Remotion 渲染：工程初始化、依赖安装、逐帧渲染。

为什么要生成一份独立工程而不是复用前端
--------------------------------------
Remotion 需要自己的 `package.json` + 入口文件 + Chromium 运行时，与 Vue 前端
的 Vite 构建链完全无关。放在数据目录下还有个好处：`npm install` 只做一次，
后续所有任务共用同一份 `node_modules`。

路径处理
--------
Windows 上通过 `cmd /c` 调 `npx`，中文路径一旦进入命令行就可能被代码页破坏，
所以命令行里只出现**相对路径**：图片先复制进工程的 `public/runs/<task>/`，
props 与输出也都放在工程目录内，渲染完再把成品移出去。
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Callable

from app.core.constants import ErrorCode
from app.core.errors import AppError, tool_unavailable
from app.services.agent.settings import AgentSettings

logger = logging.getLogger(__name__)

_TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
_PROGRESS_RE = re.compile(r"(?:Rendered|Encoded)\s+(\d+)\s*/\s*(\d+)", re.IGNORECASE)

_INSTALL_TIMEOUT = 900   # npm install 首次可能很慢（含 Chromium 依赖）
_RENDER_TIMEOUT = 3600

# 常见的本地 Chromium：有就复用，省掉 Remotion 首次下载 headless shell（约 150MB）
_BROWSER_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
)


def _log_tail(text: str, lines: int = 6) -> str:
    return "\n".join((text or "").strip().splitlines()[-lines:])


def _wrap_cmd(cmd: list[str]) -> list[str]:
    """Windows 上 .cmd 脚本必须经 cmd.exe 解释。"""
    if os.name == "nt":
        return ["cmd", "/c", *cmd]
    return cmd


class RemotionRenderer:
    def __init__(self, settings: AgentSettings) -> None:
        self.settings = settings

    # ---------- 工程准备 ----------

    def project_dir(self) -> Path:
        return self.settings.remotion_dir()

    def ensure_project(self, *, on_progress: Callable[[str], None] | None = None) -> Path:
        """确保 Remotion 工程存在且依赖已安装。"""
        node = self.settings.node_path()
        npm = self.settings.npm_path()
        if not node or not npm:
            raise tool_unavailable(["Node.js（渲染需要 Node 18+，请安装后重启服务）"])

        project = self.project_dir()
        project.mkdir(parents=True, exist_ok=True)
        self._sync_template(project)

        if not (project / "node_modules" / "remotion").exists():
            if on_progress:
                on_progress("首次使用，正在安装渲染依赖（约 2~5 分钟）")
            self._npm_install(project, npm)
            if on_progress:
                on_progress("渲染依赖安装完成")
        return project

    @staticmethod
    def _sync_template(project: Path) -> None:
        """把内置模板同步到工程目录。

        `package.json` 只在缺失时写入——用户可能自己加了依赖；
        源码文件每次覆盖，保证渲染逻辑始终与后端版本一致。
        """
        if not _TEMPLATE_DIR.exists():
            raise AppError(ErrorCode.INTERNAL_ERROR, "内置 Remotion 模板缺失，请重新安装程序")

        project.mkdir(parents=True, exist_ok=True)
        pkg = project / "package.json"
        if not pkg.exists():
            shutil.copy2(_TEMPLATE_DIR / "package.json", pkg)

        for name in ("remotion.config.ts", "tsconfig.json"):
            src = _TEMPLATE_DIR / name
            if src.exists():
                shutil.copy2(src, project / name)

        src_dir = project / "src"
        src_dir.mkdir(parents=True, exist_ok=True)
        for tsx in (_TEMPLATE_DIR / "src").glob("*.ts*"):
            shutil.copy2(tsx, src_dir / tsx.name)

        (project / "public").mkdir(exist_ok=True)
        (project / "out").mkdir(exist_ok=True)

    def _subprocess_env(self) -> dict[str, str]:
        """为 npm / remotion 子进程准备环境变量。

        npm 安装依赖时会派生子进程执行 postinstall 脚本，这些子进程靠 PATH
        查找 node —— 只把 npm 的绝对路径传进命令行并不够。把随包 node 所在
        目录前置到 PATH，可让「目标机器原本没装 Node」的分发场景正常工作。
        """
        env = dict(os.environ)
        node = self.settings.node_path()
        if node:
            node_dir = str(Path(node).parent)
            parts = [p for p in env.get("PATH", "").split(os.pathsep) if p]
            if node_dir not in parts:
                env["PATH"] = os.pathsep.join([node_dir, *parts])
        return env

    def _npm_install(self, project: Path, npm: str) -> None:
        cmd = [npm, "install", "--no-audit", "--no-fund", "--loglevel=error"]
        # 首次成片要拉 200+ 个包，官方源在国内经常慢到超时
        registry = self.settings.npm_registry()
        if registry:
            cmd.append(f"--registry={registry}")
        cmd = _wrap_cmd(cmd)
        logger.info("安装 Remotion 依赖：%s", " ".join(cmd))
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(project),
                env=self._subprocess_env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_INSTALL_TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                "安装渲染依赖超时（超过 15 分钟）：请检查网络，或在设置中指定国内 npm 镜像",
            ) from exc
        except OSError as exc:
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED, f"无法执行 npm：{exc}"
            ) from exc

        if proc.returncode != 0:
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                f"渲染依赖安装失败：{_log_tail(proc.stderr or proc.stdout)}",
            )

    # ---------- 渲染 ----------

    def render(
        self,
        *,
        task_id: str,
        props: dict,
        images: dict[int, Path],
        out_file: Path,
        on_progress: Callable[[float], None] | None = None,
        check_control: Callable[[], None] | None = None,
    ) -> Path:
        """渲染成片。`props` 里的 src 是 `images/xxx.png`，这里改写为 public 下的路径。"""
        project = self.ensure_project()
        node = self.settings.node_path()
        npm = self.settings.npm_path()
        assert node and npm

        # 1) 图片进 public/runs/<task>/images/，props 与输出都放工程内（纯 ASCII 相对路径）
        run_public = project / "public" / "runs" / task_id
        if run_public.exists():
            shutil.rmtree(run_public, ignore_errors=True)
        (run_public / "images").mkdir(parents=True, exist_ok=True)
        for idx, src_path in images.items():
            if src_path and Path(src_path).exists():
                shutil.copy2(src_path, run_public / "images" / Path(src_path).name)

        payload = json.loads(json.dumps(props))  # 深拷贝，避免改动调用方数据
        for scene in payload.get("scenes", []):
            src = str(scene.get("src") or "")
            if src:
                scene["src"] = f"runs/{task_id}/{src}"

        props_path = project / "out" / f"{task_id}.props.json"
        props_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

        rel_out = f"out/{task_id}.mp4"
        render_out = project / rel_out
        if render_out.exists():
            render_out.unlink()

        # 2) 组装命令
        cmd = [
            npm, "exec", "--yes", "--",
            "remotion", "render", "src/index.ts", "AgentVideo", rel_out,
            f"--props=out/{task_id}.props.json",
            f"--concurrency={self._concurrency()}",
            "--log=info",
        ]
        browser = self._browser_executable()
        if browser:
            cmd.append(f"--browser-executable={browser}")

        logger.info("[agent] 开始渲染：%s", " ".join(cmd))
        self._run_render(_wrap_cmd(cmd), project, on_progress=on_progress, check_control=check_control)

        if not render_out.exists() or render_out.stat().st_size == 0:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "渲染未产出有效视频文件")

        out_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(render_out), str(out_file))
        try:
            props_path.unlink()
        except OSError:
            pass
        return out_file

    def _run_render(
        self,
        cmd: list[str],
        project: Path,
        *,
        on_progress: Callable[[float], None] | None,
        check_control: Callable[[], None] | None,
    ) -> None:
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=str(project),
                env=self._subprocess_env(),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
            )
        except OSError as exc:
            raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, f"无法启动渲染进程：{exc}") from exc

        tail: list[str] = []
        started = time.time()
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                if check_control:
                    check_control()
                line = line.rstrip()
                if not line:
                    continue
                tail.append(line)
                if len(tail) > 40:
                    tail.pop(0)

                match = _PROGRESS_RE.search(line)
                if match and on_progress:
                    done, total = int(match.group(1)), max(int(match.group(2)), 1)
                    on_progress(min(done / total * 100, 99.0))

                if time.time() - started > _RENDER_TIMEOUT:
                    proc.kill()
                    raise AppError(ErrorCode.MEDIA_PROCESS_FAILED, "渲染超时（超过 1 小时）")
            proc.wait(timeout=60)
        finally:
            if proc.poll() is None:
                proc.kill()

        if proc.returncode != 0:
            message = _log_tail("\n".join(tail), 8)
            hint = ""
            low = message.lower()
            if "chrome" in low or "browser" in low:
                hint = "（浏览器启动失败：可在设置中指定 Chrome/Edge 路径）"
            elif "cannot find module" in low or "npm err" in low:
                hint = "（依赖不完整：删除 remotion 工程目录后重试，会自动重新安装）"
            raise AppError(
                ErrorCode.MEDIA_PROCESS_FAILED,
                f"视频渲染失败{hint}：{message or '未知错误'}",
            )

    # ---------- 环境探测 ----------

    def status(self) -> dict:
        """供设置页/健康检查展示。"""
        node = self.settings.node_path()
        npm = self.settings.npm_path()
        project = self.project_dir()
        installed = (project / "node_modules" / "remotion").exists()
        return {
            "node": node,
            "npm": npm,
            "node_version": self._node_version(node),
            "project_dir": str(project),
            "deps_installed": installed,
            "browser": self._browser_executable(),
            "ready": bool(node and npm),
        }

    @staticmethod
    def _node_version(node: str | None) -> str | None:
        if not node:
            return None
        try:
            proc = subprocess.run(
                [node, "-v"], capture_output=True, text=True, timeout=10, check=False
            )
            return (proc.stdout or "").strip() or None
        except (OSError, subprocess.SubprocessError):
            return None

    @staticmethod
    def _concurrency() -> int:
        cores = os.cpu_count() or 4
        # 渲染是 CPU 密集（逐帧截图 + 编码），留一半给系统
        return max(1, min(8, cores // 2))

    @staticmethod
    def _browser_executable() -> str | None:
        for candidate in _BROWSER_CANDIDATES:
            if Path(candidate).exists():
                return candidate
        return None
