"""GPT 二次元图去噪工具的运行时解析与配置。

原项目位于 ``D:\\gpt洗图``，拥有独立的 ``.venv``（torch / spandrel）和模型目录。
工作台不安装这些重依赖，也不复制模型，只在执行任务时调用原项目的 CLI；
本模块负责定位解释器与脚本、探测可用性，并在提交时生成任务参数。
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from app.core.constants import TaskType
from app.services.settings_service import SettingsService

#: 默认安装位置；可用「设置 → 创作工具」中的路径项覆盖。
DEFAULT_HOME = Path("D:/gpt洗图")


class AnimeDenoiseService:
    """去噪运行时的路径解析与任务提交。"""

    def __init__(self, db) -> None:
        self.settings = SettingsService(db)

    def resolve(self) -> dict[str, str] | None:
        """返回 ``home/python/script`` 三元组；缺少脚本或可用解释器时返回 None。"""
        raw = self.settings.get("tools.anime_denoise_home") or str(DEFAULT_HOME)
        home = Path(str(raw)).expanduser()
        script = home / "denoise.py"
        if not script.is_file():
            return None

        configured = self.settings.get("tools.anime_denoise_python")
        if configured:
            python = Path(str(configured)).expanduser()
            if not python.is_file():
                return None
        else:
            # Windows 的 venv 用 Scripts/python.exe，类 Unix 用 bin/python。
            candidates = [
                home / ".venv" / "Scripts" / "python.exe",
                home / ".venv" / "bin" / "python",
            ]
            python = next((p for p in candidates if p.is_file()), None)
            if python is None:
                return None

        return {
            "home": str(home),
            "python": str(python),
            "script": str(script),
            "models": str(home / "models"),
        }

    def runtime_env(self, runtime: dict[str, str], output_dir: Path | None = None) -> dict[str, str]:
        """构造子进程环境：UTF-8 输出，可选把结果写到指定目录。"""
        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        if output_dir is not None:
            env["ANIME_DENOISE_OUTPUT"] = str(output_dir)
        return env

    def submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        """按素材逐条创建去噪任务（实际执行见 ``tasks/jobs.py``）。"""
        from app.services.tool_service import ToolService

        tool = ToolService(self.settings.db)
        tool._require("anime_denoise")  # noqa: SLF001 - 统一走 ToolService 的依赖探测
        return tool._submit_batch(  # noqa: SLF001
            type_=TaskType.ANIME_DENOISE,
            ids=[int(i) for i in payload["material_ids"]],
            params={k: v for k, v in payload.items() if k != "material_ids"},
            title_prefix="GPT 图去噪",
        )
