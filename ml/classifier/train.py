"""LoRA fine-tuning of CodeBERT for defect classification.

Requires the backend `ml` extra:
    uv run --project ../../backend --extra ml python train.py --mutations data/mutations.jsonl

On a GPU (e.g. Colab T4) fp16 is enabled automatically. The mutation dataset is
imbalanced (boundary dominates), so the loss is class-weighted by default.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import torch
from dataset import (
    Example,
    label_index,
    load_codexglue,
    load_mutations,
    split_by_project,
)
from datasets import Dataset
from peft import LoraConfig, TaskType, get_peft_model
from sklearn.metrics import f1_score
from sklearn.utils.class_weight import compute_class_weight
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    Trainer,
    TrainingArguments,
)


class WeightedTrainer(Trainer):
    """Trainer with class-weighted cross-entropy (handles label imbalance)."""

    def __init__(self, *args, class_weights: torch.Tensor | None = None, **kwargs):
        super().__init__(*args, **kwargs)
        self.class_weights = class_weights

    def compute_loss(self, model, inputs, return_outputs=False, **kwargs):
        labels = inputs.pop("labels")
        outputs = model(**inputs)
        logits = outputs.logits
        weight = self.class_weights
        if weight is not None:
            weight = weight.to(logits.device)
        loss = torch.nn.functional.cross_entropy(logits, labels, weight=weight)
        return (loss, outputs) if return_outputs else loss


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--codexglue", type=Path, help="Devign JSONL")
    parser.add_argument("--mutations", type=Path, help="mutation JSONL from mutate.py")
    parser.add_argument("--base-model", default="microsoft/codebert-base")
    parser.add_argument("--output", type=Path, default=Path("../../var/models/codebert-defect"))
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument("--epochs", type=float, default=6)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--warmup-ratio", type=float, default=0.08)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument(
        "--no-class-weights", action="store_true", help="disable balanced loss weighting"
    )
    parser.add_argument("--max-examples", type=int, default=None, help="cap training examples")
    parser.add_argument(
        "--resume", action="store_true", help="resume from the last checkpoint in --output"
    )
    return parser.parse_args()


def load_examples(args: argparse.Namespace) -> list[Example]:
    examples: list[Example] = []
    if args.codexglue:
        examples += load_codexglue(args.codexglue)
    if args.mutations:
        examples += load_mutations(args.mutations)
    if not examples:
        raise SystemExit("No data: pass --codexglue and/or --mutations")
    return examples


def main() -> None:
    args = parse_args()
    examples = load_examples(args)
    labels = label_index(examples)
    id2label = {index: name for name, index in labels.items()}
    train, val, test = split_by_project(examples)
    if args.max_examples:
        train = train[: args.max_examples]
    if not val:
        val = test or train[:1]
    print(f"train/val/test = {len(train)}/{len(val)}/{len(test)} - labels: {list(labels)}")

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)

    def to_dataset(items: list[Example]) -> Dataset:
        dataset = Dataset.from_dict(
            {"code": [e.code for e in items], "label": [labels[e.label] for e in items]}
        )
        return dataset.map(
            lambda batch: tokenizer(
                batch["code"], truncation=True, max_length=args.max_length, padding="max_length"
            ),
            batched=True,
        )

    train_ds, val_ds = to_dataset(train), to_dataset(val)

    model = AutoModelForSequenceClassification.from_pretrained(
        args.base_model,
        num_labels=len(labels),
        id2label=id2label,
        label2id=labels,
    )
    lora = LoraConfig(
        task_type=TaskType.SEQ_CLS,
        r=args.lora_r,
        lora_alpha=args.lora_alpha,
        lora_dropout=0.1,
        target_modules=["query", "key", "value", "dense"],
        # The classification head is randomly initialized; train it fully.
        modules_to_save=["classifier"],
    )
    model = get_peft_model(model, lora)
    model.print_trainable_parameters()

    class_weights = None
    if not args.no_class_weights:
        y_train = [labels[e.label] for e in train]
        weights = compute_class_weight(
            "balanced", classes=np.arange(len(labels)), y=y_train
        )
        class_weights = torch.tensor(weights, dtype=torch.float)
        print("class weights:", {id2label[i]: round(float(w), 2) for i, w in enumerate(weights)})

    def metrics(prediction) -> dict[str, float]:
        predictions = np.argmax(prediction.predictions, axis=-1)
        per_class = f1_score(
            prediction.label_ids, predictions, average=None, zero_division=0,
            labels=list(range(len(labels))),
        )
        result = {
            "f1_macro": float(
                f1_score(prediction.label_ids, predictions, average="macro", zero_division=0)
            ),
            "accuracy": float((predictions == prediction.label_ids).mean()),
        }
        for index, score in enumerate(per_class):
            result[f"f1_{id2label[index]}"] = float(score)
        return result

    use_cuda = torch.cuda.is_available()
    print(f"device: {'cuda:' + torch.cuda.get_device_name(0) if use_cuda else 'CPU'}")

    training_args = TrainingArguments(
        output_dir=str(args.output / "checkpoints"),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size * 2,
        learning_rate=args.lr,
        weight_decay=0.01,
        warmup_ratio=args.warmup_ratio,
        lr_scheduler_type="cosine",
        fp16=use_cuda and not torch.cuda.is_bf16_supported(),
        bf16=use_cuda and torch.cuda.is_bf16_supported(),
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=1,
        load_best_model_at_end=True,
        metric_for_best_model="f1_macro",
        logging_steps=50,
        report_to=[],
        seed=13,
    )
    trainer = WeightedTrainer(
        model=model,
        args=training_args,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        compute_metrics=metrics,
        class_weights=class_weights,
    )
    trainer.train(resume_from_checkpoint=True if args.resume else None)

    args.output.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.output)
    tokenizer.save_pretrained(args.output)
    (args.output / "labels.json").write_text(json.dumps(id2label, indent=2), encoding="utf-8")
    (args.output / "metadata.json").write_text(
        json.dumps(
            {
                "base_model": args.base_model,
                "max_length": args.max_length,
                "lora_r": args.lora_r,
                "epochs": args.epochs,
                "train_size": len(train),
                "val_size": len(val),
                "test_size": len(test),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (args.output / "test_split.json").write_text(
        json.dumps([vars(e) for e in test], indent=2), encoding="utf-8"
    )
    print(f"saved adapter to {args.output}")


if __name__ == "__main__":
    main()
