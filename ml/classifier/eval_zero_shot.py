"""Zero-shot LLM defect classification baseline on the classifier's held-out test split.

Compares the general-purpose LLM (Ollama Qwen2.5-Coder) directly against the
fine-tuned specialized code Transformer (CodeBERT / UniXcoder + LoRA) on the
exact same held-out test split, measuring accuracy, macro-F1, and latency.

Usage:
    python ml/classifier/eval_zero_shot.py --adapter var/models/codebert-defect
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import defaultdict
from pathlib import Path

from sklearn.metrics import classification_report, confusion_matrix

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import get_settings
from app.core.llm import build_llm

SYSTEM = """\
Classify the Python snippet into EXACTLY ONE of these 5 labels:
- clean: no bug or design smell
- boundary: off-by-one loop/range, < vs <= flip, wrong index [0]/[1]/[-1], or unguarded division by len()
- operator: wrong arithmetic (+,-,*,/,//) or equality (==,!=) operator
- logic: boolean and/or flip, inverted if condition, missing return statement, or infinite while loop
- design_smell: mutable default arg (=[]), shared mutable class attr, mutating list while iterating, print() inside returning method (SRP), == None, bare except, or type(x) == T

Return JSON ONLY: {"label": "<one of the 5 labels>"}."""


def _parse_label(raw: str, valid: list[str]) -> str:
    try:
        data = json.loads(raw)
        val = str(data.get("label", "")).strip().lower()
        if val in valid:
            return val
    except json.JSONDecodeError:
        pass
    low = raw.lower()
    for lbl in valid:
        if lbl in low:
            return lbl
    return "clean"


async def run_eval(adapter_dir: Path, per_class: int | None) -> None:
    split_file = adapter_dir / "test_split.json"
    labels_file = adapter_dir / "labels.json"
    rows = json.loads(split_file.read_text(encoding="utf-8"))
    id2label = {int(k): v for k, v in json.loads(labels_file.read_text(encoding="utf-8")).items()}
    names = [id2label[i] for i in sorted(id2label)]

    if per_class is not None:
        buckets: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            if len(buckets[r["label"]]) < per_class:
                buckets[r["label"]].append(r)
        rows = [item for lbl in names for item in buckets[lbl]]

    settings = get_settings()
    llm = build_llm(settings)
    schema = {
        "title": "ZeroShotLabel",
        "type": "object",
        "properties": {"label": {"type": "string", "enum": names}},
        "required": ["label"],
    }

    y_true: list[str] = []
    y_pred: list[str] = []
    t0 = time.perf_counter()
    for idx, row in enumerate(rows, 1):
        raw = await llm.complete(
            SYSTEM,
            f"```python\n{row['code']}\n```",
            json_schema=schema,
            temperature=0.0,
            max_tokens=32,
        )
        pred = _parse_label(raw, names)
        y_true.append(row["label"])
        y_pred.append(pred)
        if idx % 25 == 0 or idx == len(rows):
            print(f"  evaluated {idx}/{len(rows)} ({time.perf_counter() - t0:.1f}s)", flush=True)

    elapsed = time.perf_counter() - t0
    report = classification_report(y_true, y_pred, labels=names, zero_division=0)
    report_dict = classification_report(
        y_true, y_pred, labels=names, zero_division=0, output_dict=True
    )
    matrix = confusion_matrix(y_true, y_pred, labels=names).tolist()

    out = {
        "model": f"{settings.llm_provider}:{settings.ollama_model}",
        "samples": len(rows),
        "macro_f1": round(float(report_dict["macro avg"]["f1-score"]), 4),
        "accuracy": round(float(report_dict["accuracy"]), 4),
        "avg_latency_ms": round(elapsed * 1000 / max(1, len(rows)), 1),
        "per_class": {n: report_dict[n] for n in names},
        "confusion_matrix": matrix,
        "labels": names,
    }
    out_path = adapter_dir / "zero_shot_eval.json"
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nZero-shot baseline ({out['model']}, {len(rows)} samples, {out['avg_latency_ms']} ms/sample):")
    print(report)
    print(f"saved -> {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", type=Path, default=REPO_ROOT / "var" / "models" / "codebert-defect")
    parser.add_argument("--per-class", type=int, default=40, help="stratified samples per class (None=all)")
    args = parser.parse_args()
    asyncio.run(run_eval(args.adapter, args.per_class if args.per_class > 0 else None))


if __name__ == "__main__":
    main()
