"""QLoRA 训练编排服务：环境探测、训练命令生成、训练执行与评测记录。

职责边界：
- 本服务不编造训练结果，不下载数据集内容；只做「能否训练」的真实探测、
  训练命令组装、脚本执行与产物的读取汇总。
- 真实训练需要用户在本机补齐 peft/bitsandbytes 依赖并下载基座权重；
  缺依赖时 environment() 如实返回 ready=false 与 missing 清单。
- 所有训练配置带 seed，产物 summary.json 保留完整超参，保证论文可复现。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.core.config import config
from app.core.errors import not_found, validation_error

__all__ = ["LoraService"]

_TRAIN_REQUIRED = ("torch", "transformers", "peft", "bitsandbytes", "datasets", "accelerate")


class LoraService:
    """QLoRA 训练的探测、执行与评测。"""

    def __init__(self, base_dir: str | Path | None = None) -> None:
        root = Path(base_dir) if base_dir else Path(config.data_dir)
        self.output_root = root / "lora_output"
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.eval_path = self.output_root / "evaluations.json"

    # ------------------------------------------------------------------
    # 环境探测
    # ------------------------------------------------------------------
    def environment(self) -> dict[str, Any]:
        missing: list[str] = []
        for name in _TRAIN_REQUIRED:
            try:
                __import__(name)
            except ImportError:
                missing.append(name)

        cuda_available = False
        gpu = ""
        vram_gb = 0.0
        torch_version = ""
        try:
            import torch

            torch_version = getattr(torch, "__version__", "")
            cuda_available = bool(torch.cuda.is_available())
            if cuda_available:
                gpu = torch.cuda.get_device_name(0)
                vram_gb = round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 2)
        except ImportError:
            missing.append("torch")

        ready = not missing and cuda_available
        reasons: list[str] = []
        if missing:
            reasons.append("缺少依赖：" + "、".join(missing))
        if not cuda_available and not missing:
            reasons.append("未检测到 CUDA GPU，6GB 显存配置无法运行")

        return {
            "ready": ready,
            "missing": missing,
            "cuda_available": cuda_available,
            "gpu": gpu,
            "vram_gb": vram_gb,
            "torch_version": torch_version,
            "reasons": reasons,
            "install_hint": "pip install " + " ".join(missing) if missing else "",
        }

    # ------------------------------------------------------------------
    # 训练命令
    # ------------------------------------------------------------------
    def build_command(
        self,
        name: str,
        *,
        base_model: str = "Qwen/Qwen2.5-1.5B-Instruct",
        epochs: int = 3,
        batch_size: int = 1,
        grad_accum: int = 8,
        lr: float = 2e-4,
        lora_r: int = 16,
        max_seq_len: int = 512,
        seed: int = 42,
    ) -> dict[str, Any]:
        if lora_r < 1 or lora_r > 64:
            raise validation_error("lora_r 需在 1–64 之间")
        if epochs < 1 or epochs > 20:
            raise validation_error("epochs 需在 1–20 之间")
        if max_seq_len < 128 or max_seq_len > 1024:
            raise validation_error("max_seq_len 需在 128–1024 之间")

        export_dir = Path(config.data_dir) / "instruction_datasets" / "exports" / name
        train_file = export_dir / "train.jsonl"
        eval_file = export_dir / "eval.jsonl"
        if not train_file.exists() or not eval_file.exists():
            raise not_found(f"请先导出指令数据集（{name}）的 train.jsonl / eval.jsonl")

        script = Path(__file__).resolve().parents[1] / "scripts" / "train_lora.py"
        output = self.output_root / name
        args = [
            sys.executable,
            str(script),
            "--train-file", str(train_file),
            "--eval-file", str(eval_file),
            "--base-model", base_model,
            "--output", str(output),
            "--epochs", str(epochs),
            "--batch-size", str(batch_size),
            "--grad-accum", str(grad_accum),
            "--lr", str(lr),
            "--lora-r", str(lora_r),
            "--max-seq-len", str(max_seq_len),
            "--seed", str(seed),
        ]
        return {
            "command": args,
            "command_text": " ".join(args),
            "train_file": str(train_file),
            "eval_file": str(eval_file),
            "output_dir": str(output),
        }

    def preview(
        self,
        name: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """预览训练配置与环境状态，不执行训练。"""
        env = self.environment()
        built = self.build_command(name, **kwargs)
        return {
            "environment": env,
            "command_text": built["command_text"],
            "output_dir": built["output_dir"],
            "can_run": env["ready"],
        }

    def start(self, name: str, *, wait: bool = False, timeout: int = 3600, **kwargs: Any) -> dict[str, Any]:
        """启动训练。缺依赖时直接返回 ready=false，不伪装成功。"""
        env = self.environment()
        if not env["ready"]:
            return {"started": False, "environment": env, "reason": "环境未就绪"}

        built = self.build_command(name, **kwargs)
        output = Path(built["output_dir"])
        log_path = output / "train_stdout.log"
        output.mkdir(parents=True, exist_ok=True)

        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if wait:
            proc = subprocess.run(
                built["command"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                creationflags=creationflags,
            )
            log_path.write_text(proc.stdout + "\n" + proc.stderr, encoding="utf-8")
            return {
                "started": True,
                "returncode": proc.returncode,
                "log_path": str(log_path),
                "output_dir": str(output),
            }

        with log_path.open("w", encoding="utf-8") as fh:
            proc = subprocess.Popen(
                built["command"],
                stdout=fh,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
        return {
            "started": True,
            "pid": proc.pid,
            "log_path": str(log_path),
            "output_dir": str(output),
        }

    # ------------------------------------------------------------------
    # 产物与评测
    # ------------------------------------------------------------------
    def status(self, name: str) -> dict[str, Any]:
        output = self.output_root / name
        summary_path = output / "summary.json"
        adapter_dir = output / "adapter"
        log_path = output / "train_log.jsonl"
        result: dict[str, Any] = {
            "trained": summary_path.exists() and adapter_dir.exists(),
            "summary": None,
            "log_steps": 0,
        }
        if summary_path.exists():
            try:
                result["summary"] = json.loads(summary_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                result["summary"] = None
        if log_path.exists():
            result["log_steps"] = sum(1 for _ in log_path.open(encoding="utf-8"))
        return result

    def save_evaluation(
        self,
        name: str,
        *,
        baseline_model: str,
        tuned_model: str,
        task: str,
        baseline_score: float,
        tuned_score: float,
        note: str = "",
    ) -> dict[str, Any]:
        """记录一组基座 vs 微调对照结果（E4），分数由评测者给出，服务不编造。"""
        if not -1e9 < baseline_score < 1e9 or not -1e9 < tuned_score < 1e9:
            raise validation_error("评分必须为有限数值")
        records: list[dict[str, Any]] = []
        if self.eval_path.exists():
            try:
                records = json.loads(self.eval_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                records = []
        record = {
            "dataset": name,
            "baseline_model": baseline_model,
            "tuned_model": tuned_model,
            "task": task,
            "baseline_score": baseline_score,
            "tuned_score": tuned_score,
            "delta": round(tuned_score - baseline_score, 6),
            "note": note,
        }
        records.append(record)
        self.eval_path.write_text(
            json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return record

    def list_evaluations(self) -> list[dict[str, Any]]:
        if not self.eval_path.exists():
            return []
        try:
            return json.loads(self.eval_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
