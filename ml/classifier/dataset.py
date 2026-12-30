"""Dataset assembly for the defect classifier.

Every example keeps its `project` so train/val/test splits can be made at the
project level (snippet-level splits leak near-duplicates).
"""

from __future__ import annotations

import gzip
import json
import random
from dataclasses import dataclass
from pathlib import Path

# Index 0 is always "clean"; mutation labels are appended after it.
BINARY_LABELS = ["clean", "defect"]


@dataclass
class Example:
    code: str
    label: str
    source: str
    project: str


def _open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open(encoding="utf-8")


def load_codexglue(path: Path) -> list[Example]:
    """CodeXGLUE defect detection JSONL: {"func": ..., "target": 0/1, "project": ...}."""
    examples: list[Example] = []
    with _open_text(path) as fh:
        for line in fh:
            row = json.loads(line)
            label = "defect" if int(row["target"]) == 1 else "clean"
            examples.append(
                Example(
                    code=row["func"],
                    label=label,
                    source="codexglue",
                    project=str(row.get("project", "unknown")),
                )
            )
    return examples


def load_mutations(path: Path) -> list[Example]:
    """Mutation JSONL (or .jsonl.gz) produced by mutate.py: {"code", "label", "project"}."""
    examples: list[Example] = []
    with _open_text(path) as fh:
        for line in fh:
            row = json.loads(line)
            examples.append(
                Example(
                    code=row["code"],
                    label=row["label"],
                    source="mutation",
                    project=row.get("project", "unknown"),
                )
            )
    return examples


def label_index(examples: list[Example]) -> dict[str, int]:
    labels = sorted({e.label for e in examples}, key=lambda name: (name != "clean", name))
    return {label: index for index, label in enumerate(labels)}


def split_by_project(
    examples: list[Example], seed: int = 13, ratios: tuple[float, float, float] = (0.8, 0.1, 0.1)
) -> tuple[list[Example], list[Example], list[Example]]:
    projects = sorted({e.project for e in examples})
    random.Random(seed).shuffle(projects)
    train_end = int(len(projects) * ratios[0])
    val_end = train_end + int(len(projects) * ratios[1])
    groups = {
        "train": set(projects[:train_end]),
        "val": set(projects[train_end:val_end]),
        "test": set(projects[val_end:]),
    }
    return tuple(  # type: ignore[return-value]
        [e for e in examples if e.project in groups[name]] for name in ("train", "val", "test")
    )
