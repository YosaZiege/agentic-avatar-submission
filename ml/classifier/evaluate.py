"""Evaluate the fine-tuned adapter: per-class F1, confusion matrix, error samples."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from dataset import Example, label_index, load_mutations
from datasets import Dataset
from peft import PeftModel
from sklearn.metrics import classification_report, confusion_matrix
from transformers import AutoModelForSequenceClassification, AutoTokenizer


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--mutations", type=Path, required=True)
    parser.add_argument("--max-length", type=int, default=256)
    parser.add_argument("--out", type=Path, default=None)
    return parser.parse_args()


def load_test_examples(adapter: Path, mutations: Path) -> list[Example]:
    """Prefer the held-out test split saved by train.py over the whole dataset."""
    split_file = adapter / "test_split.json"
    if split_file.exists():
        rows = json.loads(split_file.read_text(encoding="utf-8"))
        return [Example(**row) for row in rows]
    return load_mutations(mutations)


def _adapter_meta(adapter: Path) -> tuple[str, int]:
    base_model = "microsoft/codebert-base"
    max_length = 256
    cfg_path = adapter / "adapter_config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        base_model = cfg.get("base_model_name_or_path") or base_model
    meta_path = adapter / "metadata.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        base_model = meta.get("base_model") or base_model
        max_length = int(meta.get("max_length") or max_length)
    return base_model, max_length


def main() -> None:
    args = parse_args()
    examples = load_test_examples(args.adapter, args.mutations)
    labels_path = args.adapter / "labels.json"
    if labels_path.exists():
        id2label = {int(k): v for k, v in json.loads(labels_path.read_text(encoding="utf-8")).items()}
        labels = {v: k for k, v in id2label.items()}
    else:
        labels = label_index(examples)
        id2label = {index: name for name, index in labels.items()}
    outdir = args.out or args.adapter
    outdir.mkdir(parents=True, exist_ok=True)

    base_model, meta_max_len = _adapter_meta(args.adapter)
    max_length = args.max_length or meta_max_len

    import torch

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(args.adapter)
    base = AutoModelForSequenceClassification.from_pretrained(
        base_model, num_labels=len(labels), id2label=id2label, label2id=labels
    )
    model = PeftModel.from_pretrained(base, args.adapter).to(device)
    model.eval()

    dataset = Dataset.from_dict(
        {"code": [e.code for e in examples], "label": [labels[e.label] for e in examples]}
    )

    predictions: list[int] = []
    with torch.no_grad():
        for start in range(0, len(dataset), 32):
            batch = dataset[start : start + 32]
            inputs = tokenizer(
                batch["code"],
                truncation=True,
                max_length=max_length,
                padding=True,
                return_tensors="pt",
            ).to(device)
            logits = model(**inputs).logits
            predictions.extend(torch.argmax(logits, dim=-1).cpu().tolist())

    targets = dataset["label"]
    names = [id2label[i] for i in sorted(id2label)]
    report = classification_report(targets, predictions, target_names=names, zero_division=0)
    report_dict = classification_report(
        targets, predictions, target_names=names, zero_division=0, output_dict=True
    )
    matrix = confusion_matrix(targets, predictions).tolist()

    (outdir / "evaluation.md").write_text(
        f"# Defect classifier evaluation ({base_model})\n\n```\n" + report + "```\n\n"
        + "Confusion matrix (rows=true, cols=pred):\n```\n" + json.dumps(matrix) + "\n```\n",
        encoding="utf-8",
    )
    (outdir / "evaluation.json").write_text(
        json.dumps(
            {
                "base_model": base_model,
                "macro_f1": round(float(report_dict["macro avg"]["f1-score"]), 4),
                "accuracy": round(float(report_dict["accuracy"]), 4),
                "report": report,
                "per_class": {n: report_dict[n] for n in names},
                "confusion_matrix": matrix,
                "labels": names,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"Base model: {base_model}")
    print(report)
    print("confusion matrix:", np.array(matrix).shape)


if __name__ == "__main__":
    main()
