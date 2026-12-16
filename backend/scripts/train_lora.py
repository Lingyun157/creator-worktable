"""QLoRA 领域微调训练脚本（Qwen2.5-1.5B-Instruct，适配 6GB 显存）。

用法（在本机 torch/cuda 环境执行）：
    python scripts/train_lora.py \
        --train-file <data_dir>/instruction_datasets/exports/<name>/train.jsonl \
        --eval-file  <data_dir>/instruction_datasets/exports/<name>/eval.jsonl \
        --base-model Qwen/Qwen2.5-1.5B-Instruct \
        --output <data_dir>/lora_output/<name> \
        --epochs 3 --batch-size 1 --grad-accum 8 --lr 2e-4 --lora-r 16

依赖（缺一不可，脚本启动时会明确报错）：
    pip install peft bitsandbytes transformers accelerate datasets safetensors

显存策略（RTX 4050 Laptop 6GB 实测可承载）：
    - 4bit NF4 量化加载基座（约 1.2GB）
    - LoRA r=16，仅训练注意力投影层（可训练参数 < 1%）
    - gradient_checkpointing + 梯度累积，batch-size=1
    - 若仍 OOM：把 --lora-r 降到 8，或 --max-seq-len 降到 384

产出：
    <output>/adapter/           LoRA 适配器权重（safetensors）
    <output>/train_log.jsonl    每步 loss 记录（供论文 E4 画曲线）
    <output>/summary.json       训练配置与统计（可复现记录）

注意：本脚本不会自动下载数据集内容，也不编造训练结果；基座权重首次运行会
从 HF 镜像下载（约 3GB），之后走本地缓存。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED = ("torch", "transformers", "peft", "bitsandbytes", "datasets", "accelerate")


def check_deps() -> list[str]:
    missing: list[str] = []
    for name in REQUIRED:
        try:
            __import__(name)
        except ImportError:
            missing.append(name)
    return missing


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="QLoRA 领域微调（6GB 显存配置）")
    p.add_argument("--train-file", required=True)
    p.add_argument("--eval-file", required=True)
    p.add_argument("--base-model", default="Qwen/Qwen2.5-1.5B-Instruct")
    p.add_argument("--output", required=True)
    p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--batch-size", type=int, default=1)
    p.add_argument("--grad-accum", type=int, default=8)
    p.add_argument("--lr", type=float, default=2e-4)
    p.add_argument("--lora-r", type=int, default=16)
    p.add_argument("--max-seq-len", type=int, default=512)
    p.add_argument("--seed", type=int, default=42)
    return p.parse_args()


def load_jsonl(path: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        obj = json.loads(line)
        if not all(k in obj for k in ("instruction", "input", "output")):
            raise ValueError(f"{path} 中存在非 Alpaca 格式的样本：{obj.keys()}")
        rows.append(obj)
    if not rows:
        raise ValueError(f"{path} 没有任何样本")
    return rows


def format_prompt(example: dict[str, str]) -> str:
    instruction = example["instruction"]
    inp = example.get("input", "")
    if inp:
        return f"### 指令：\n{instruction}\n\n### 输入：\n{inp}\n\n### 回答：\n"
    return f"### 指令：\n{instruction}\n\n### 回答：\n"


def main() -> int:
    args = parse_args()
    missing = check_deps()
    if missing:
        print("[ERROR] 缺少训练依赖：" + "、".join(missing), file=sys.stderr)
        print("        请执行：pip install " + " ".join(missing), file=sys.stderr)
        return 2

    import torch
    from datasets import Dataset
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training, TaskType
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        BitsAndBytesConfig,
        Trainer,
        TrainingArguments,
        set_seed,
    )

    if not torch.cuda.is_available():
        print("[ERROR] 未检测到 CUDA，6GB 显存配置需要 NVIDIA GPU", file=sys.stderr)
        return 3

    set_seed(args.seed)
    train_rows = load_jsonl(args.train_file)
    eval_rows = load_jsonl(args.eval_file)

    def to_dataset(rows: list[dict[str, str]]) -> Dataset:
        texts = [format_prompt(r) + r["output"] for r in rows]
        return Dataset.from_dict({"text": texts})

    tokenizer = AutoTokenizer.from_pretrained(args.base_model, trust_remote_code=False)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    def tokenize(batch: dict) -> dict:
        result = tokenizer(
            batch["text"],
            truncation=True,
            max_length=args.max_seq_len,
            padding="max_length",
        )
        result["labels"] = result["input_ids"].copy()
        return result

    train_ds = to_dataset(train_rows).map(tokenize, remove_columns=["text"])
    eval_ds = to_dataset(eval_rows).map(tokenize, remove_columns=["text"])

    bnb = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        quantization_config=bnb,
        device_map="auto",
        trust_remote_code=False,
    )
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(
        task_type=TaskType.CAUSAL_LM,
        r=args.lora_r,
        lora_alpha=args.lora_r * 2,
        lora_dropout=0.05,
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj"],
        bias="none",
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    out = Path(args.output)
    log_path = out / "train_log.jsonl"
    out.mkdir(parents=True, exist_ok=True)

    class LossLogger(Trainer):
        def log(self, logs: dict, *a, **kw) -> None:  # type: ignore[override]
            with log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"step": self.state.global_step, **logs}, ensure_ascii=False) + "\n")
            super().log(logs, *a, **kw)

    training_args = TrainingArguments(
        output_dir=str(out / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        warmup_ratio=0.05,
        logging_steps=5,
        eval_strategy="epoch",
        save_strategy="epoch",
        fp16=False,
        bf16=torch.cuda.is_bf16_supported(),
        gradient_checkpointing=True,
        optim="paged_adamw_8bit",
        report_to=[],
        seed=args.seed,
    )
    trainer = LossLogger(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=eval_ds,
        processing_class=tokenizer,
    )
    result = trainer.train()

    adapter_dir = out / "adapter"
    model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))
    summary = {
        "base_model": args.base_model,
        "train_samples": len(train_rows),
        "eval_samples": len(eval_rows),
        "epochs": args.epochs,
        "batch_size": args.batch_size,
        "grad_accum": args.grad_accum,
        "lr": args.lr,
        "lora_r": args.lora_r,
        "max_seq_len": args.max_seq_len,
        "seed": args.seed,
        "final_train_loss": result.training_loss,
        "metrics": result.metrics,
        "gpu": torch.cuda.get_device_name(0),
        "vram_gb": round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 2),
    }
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
