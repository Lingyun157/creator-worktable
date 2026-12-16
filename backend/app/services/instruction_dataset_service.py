"""指令数据集服务：为 LoRA 微调构造 Alpaca 格式样本（FR-03 / FR-13 延伸）。

与 DatasetService（视觉分类集）的区别：
- DatasetService 管理「视频/图像 → 领域标签」样本，服务视觉分类头（E1）。
- 本服务管理「instruction / input / output 三元组」样本，服务 Qwen2.5-1.5B
  的 QLoRA 领域微调（E4）。两者的数据血缘都保留 source 字段，互不混用。

设计约束：
- 不编造数据：本服务只做样本的录入、校验、划分、导出与导入，output 由使用者
  提供（人工撰写或外部 LLM 生成后导入），服务本身不生产内容。
- 固定种子 8:2 划分，保证论文实验可复现。
- 导出为 Alpaca JSONL：{"instruction":..., "input":..., "output":...}，
  每行一个 JSON 对象，可直接被 LLaMA-Factory / transformers 读取。
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from app.core.config import config
from app.core.errors import not_found, validation_error

__all__ = ["InstructionDatasetService"]


class InstructionDatasetService:
    """指令数据集的构建、校验、划分与导出。数据集以 JSON 文件持久化。"""

    DOMAINS = ("general", "game", "ecommerce", "life", "tech")

    def __init__(self, base_dir: str | Path | None = None) -> None:
        root = Path(base_dir) if base_dir else Path(config.data_dir)
        self.dir = root / "instruction_datasets"
        self.dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------
    def _path(self, name: str) -> Path:
        safe = "".join(c for c in name if c.isalnum() or c in ("-", "_", "·")).strip()
        if not safe:
            raise validation_error("数据集名称不合法")
        return self.dir / f"{safe}.json"

    def _load(self, name: str) -> dict[str, Any]:
        path = self._path(name)
        if not path.exists():
            raise not_found(f"指令数据集不存在：{name}")
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise validation_error(f"数据集文件损坏：{exc}") from exc

    def _save(self, name: str, payload: dict[str, Any]) -> None:
        self._path(name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @staticmethod
    def _validate_example(raw: dict[str, Any]) -> dict[str, str]:
        instruction = str(raw.get("instruction", "")).strip()
        output = str(raw.get("output", "")).strip()
        if not instruction:
            raise validation_error("instruction 不能为空")
        if not output:
            raise validation_error("output 不能为空（不接受无答案样本）")
        return {
            "instruction": instruction,
            "input": str(raw.get("input", "")).strip(),
            "output": output,
            "domain": str(raw.get("domain", "general")).strip() or "general",
            "source": str(raw.get("source", "manual")).strip() or "manual",
        }

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    def create(
        self,
        name: str,
        *,
        domain: str = "general",
        description: str = "",
        split_seed: int = 42,
        train_ratio: float = 0.8,
    ) -> dict[str, Any]:
        path = self._path(name)
        if path.exists():
            raise validation_error(f"指令数据集已存在：{name}")
        payload = {
            "name": name,
            "domain": domain if domain in self.DOMAINS else "general",
            "description": description,
            "split_seed": split_seed,
            "train_ratio": train_ratio,
            "examples": [],
        }
        self._save(name, payload)
        return self.serialize(payload)

    def list(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for path in sorted(self.dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            items.append(self.serialize(payload))
        return items

    @staticmethod
    def serialize(payload: dict[str, Any]) -> dict[str, Any]:
        examples = payload.get("examples", [])
        domains: dict[str, int] = {}
        for ex in examples:
            d = ex.get("domain", "general")
            domains[d] = domains.get(d, 0) + 1
        return {
            "name": payload.get("name", ""),
            "domain": payload.get("domain", "general"),
            "description": payload.get("description", ""),
            "split_seed": payload.get("split_seed", 42),
            "train_ratio": payload.get("train_ratio", 0.8),
            "count": len(examples),
            "domains": domains,
        }

    def detail(self, name: str) -> dict[str, Any]:
        payload = self._load(name)
        result = self.serialize(payload)
        result["examples"] = payload.get("examples", [])
        return result

    def delete(self, name: str) -> bool:
        path = self._path(name)
        if not path.exists():
            raise not_found(f"指令数据集不存在：{name}")
        path.unlink()
        return True

    def add_examples(self, name: str, examples: list[dict[str, Any]]) -> dict[str, Any]:
        payload = self._load(name)
        validated = [self._validate_example(e) for e in examples]
        if not validated:
            raise validation_error("请至少提供一条样本")
        existing = payload.setdefault("examples", [])
        existing.extend(validated)
        self._save(name, payload)
        return {"added": len(validated), "total": len(existing)}

    def import_jsonl(self, name: str, content: str) -> dict[str, Any]:
        """从 Alpaca JSONL 文本导入，逐行解析；空行跳过。"""
        raw: list[dict[str, Any]] = []
        for line_no, line in enumerate(content.splitlines(), start=1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise validation_error(f"第 {line_no} 行不是合法 JSON：{exc}") from exc
            if not isinstance(obj, dict):
                raise validation_error(f"第 {line_no} 行不是 JSON 对象")
            raw.append(obj)
        return self.add_examples(name, raw)

    def delete_example(self, name: str, index: int) -> bool:
        payload = self._load(name)
        examples = payload.get("examples", [])
        if index < 0 or index >= len(examples):
            raise not_found(f"样本索引越界：{index}")
        examples.pop(index)
        self._save(name, payload)
        return True

    # ------------------------------------------------------------------
    # 划分与导出
    # ------------------------------------------------------------------
    def split(self, name: str, *, seed: int | None = None) -> dict[str, Any]:
        """按固定种子打乱并 8:2 划分，返回两组样本（不落盘，导出时使用）。"""
        payload = self._load(name)
        examples = list(payload.get("examples", []))
        if len(examples) < 2:
            raise validation_error("至少需要 2 条样本才能划分训练/验证集")
        actual_seed = payload.get("split_seed", 42) if seed is None else seed
        rng = random.Random(actual_seed)
        rng.shuffle(examples)
        ratio = float(payload.get("train_ratio", 0.8))
        cut = max(1, min(len(examples) - 1, int(len(examples) * ratio)))
        return {
            "train": examples[:cut],
            "eval": examples[cut:],
            "seed": actual_seed,
            "train_count": cut,
            "eval_count": len(examples) - cut,
        }

    def export(self, name: str, *, seed: int | None = None) -> dict[str, Any]:
        """导出 Alpaca JSONL 到 data_dir/instruction_datasets/exports/。"""
        payload = self._load(name)
        split = self.split(name, seed=seed)
        export_dir = self.dir / "exports" / "".join(
            c for c in name if c.isalnum() or c in ("-", "_", "·")
        )
        export_dir.mkdir(parents=True, exist_ok=True)
        train_path = export_dir / "train.jsonl"
        eval_path = export_dir / "eval.jsonl"
        for path, rows in ((train_path, split["train"]), (eval_path, split["eval"])):
            lines = [
                json.dumps(
                    {
                        "instruction": ex["instruction"],
                        "input": ex.get("input", ""),
                        "output": ex["output"],
                    },
                    ensure_ascii=False,
                )
                for ex in rows
            ]
            path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return {
            "train_path": str(train_path),
            "eval_path": str(eval_path),
            "train_count": split["train_count"],
            "eval_count": split["eval_count"],
            "seed": split["seed"],
            "format": "alpaca-jsonl",
        }
