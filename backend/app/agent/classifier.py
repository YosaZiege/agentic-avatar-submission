"""Defect classifier implementations behind one protocol.

`HeuristicClassifier` keeps the app runnable with no model or heavy deps.
`CodeBERTClassifier` loads the LoRA adapter trained by ml/classifier/train.py;
torch/transformers/peft are optional and imported lazily.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel

from ..schemas.diagnostics import Diagnostic

log = logging.getLogger(__name__)

PEDAGOGICAL_HINTS = {
    "clean": "No defect signature detected.",
    "boundary": "Check boundary conditions: comparisons, ranges and off-by-one errors.",
    "operator": "Check arithmetic and comparison operators - one may be wrong.",
    "logic": "Check boolean logic and control flow.",
    "design_smell": "Check Python gotchas (mutable defaults, shared class attributes) and SOLID design smells.",
    "defect": "A defect pattern was detected.",
}


class ClassifierResult(BaseModel):
    label: str
    confidence: float
    source: str
    detail: str | None = None

    @property
    def hint(self) -> str | None:
        return PEDAGOGICAL_HINTS.get(self.label)


class Classifier(Protocol):
    def classify(self, code: str, diagnostics: list[Diagnostic]) -> ClassifierResult: ...


class HeuristicClassifier:
    """Fallback: derives a coarse label from static analysis output."""

    source = "heuristic"

    def classify(self, code: str, diagnostics: list[Diagnostic]) -> ClassifierResult:
        errors = [d for d in diagnostics if d.severity == "error"]
        if any(d.code == "E999" for d in errors):
            return ClassifierResult(
                label="syntax_error", confidence=0.95, source=self.source,
                detail="The file does not parse.",
            )
        codes = {d.code for d in diagnostics}
        if "AST005" in codes:
            return ClassifierResult(
                label="boundary", confidence=0.9, source=self.source,
                detail=f"{len(diagnostics)} static finding(s), including boundary/off-by-one error.",
            )
        if codes & {"AST001", "AST002", "AST003", "AST004", "B006"}:
            return ClassifierResult(
                label="defect", confidence=0.85, source=self.source,
                detail=f"{len(diagnostics)} defect finding(s) detected.",
            )
        if any(c.startswith("SOLID-") for c in codes):
            return ClassifierResult(
                label="design_smell", confidence=0.8, source=self.source,
                detail=f"{len(diagnostics)} SOLID design finding(s).",
            )
        if diagnostics:
            return ClassifierResult(
                label="lint_or_style", confidence=0.6, source=self.source,
                detail=f"{len(diagnostics)} static analysis findings.",
            )
        return ClassifierResult(
            label="possible_logic_defect", confidence=0.4, source=self.source,
            detail="No static finding; behavior depends on runtime tests.",
        )


class CodeBERTClassifier:
    """LoRA-tuned CodeBERT sequence classifier (see ml/classifier/)."""

    source = "codebert-lora"

    def __init__(self, model_dir: Path, max_length: int = 256) -> None:
        self.model_dir = model_dir
        self.max_length = max_length
        self._tokenizer = None
        self._model = None
        self._id2label: dict[int, str] = {}
        self._torch = None
        self._load_error: str | None = None

    def _load(self) -> None:
        if self._model is not None or self._load_error is not None:
            return
        try:
            import torch
            from peft import PeftModel
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as exc:
            self._load_error = f"ML dependencies not installed: {exc}"
            log.warning(self._load_error)
            return

        labels_path = self.model_dir / "labels.json"
        if not labels_path.exists():
            self._load_error = f"labels.json not found in {self.model_dir}"
            log.warning(self._load_error)
            return
        raw = json.loads(labels_path.read_text(encoding="utf-8"))
        self._id2label = {int(key): value for key, value in raw.items()}
        label2id = {value: key for key, value in self._id2label.items()}

        base_model = "microsoft/codebert-base"
        cfg_path = self.model_dir / "adapter_config.json"
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            base_model = cfg.get("base_model_name_or_path") or base_model
        meta_path = self.model_dir / "metadata.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            base_model = meta.get("base_model") or base_model
            self.max_length = int(meta.get("max_length") or self.max_length)
        short = base_model.split("/")[-1].replace("-base", "")
        self.source = f"{short}-lora"

        try:
            self._tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
            base = AutoModelForSequenceClassification.from_pretrained(
                base_model,
                num_labels=len(self._id2label),
                id2label=self._id2label,
                label2id=label2id,
            )
            self._model = PeftModel.from_pretrained(base, str(self.model_dir))
            self._model.eval()
            self._torch = torch
        except Exception as exc:  # noqa: BLE001 - model loading can fail in many ways
            self._load_error = f"Failed to load classifier: {type(exc).__name__}: {exc}"
            log.warning(self._load_error)

    def classify(self, code: str, diagnostics: list[Diagnostic]) -> ClassifierResult:
        self._load()
        if self._model is None or self._tokenizer is None or self._torch is None:
            fallback = HeuristicClassifier().classify(code, diagnostics)
            fallback.detail = (fallback.detail or "") + f" ({self._load_error})"
            return fallback

        torch = self._torch
        inputs = self._tokenizer(
            code, truncation=True, max_length=self.max_length, return_tensors="pt"
        )
        with torch.no_grad():
            logits = self._model(**inputs).logits
        probs = torch.softmax(logits, dim=-1)[0]
        top = int(torch.argmax(probs))
        confidence = float(probs[top])
        label = self._id2label.get(top, str(top))
        ordered = sorted(
            ((self._id2label.get(int(i), str(i)), float(p)) for i, p in enumerate(probs)),
            key=lambda item: item[1],
            reverse=True,
        )
        detail = "top-2: " + ", ".join(f"{name} {prob:.2f}" for name, prob in ordered[:2])
        return ClassifierResult(
            label=label, confidence=confidence, source=self.source, detail=detail
        )


def build_classifier(model_dir: Path, enabled: bool = True) -> Classifier:
    if enabled and (model_dir / "labels.json").exists():
        return CodeBERTClassifier(model_dir)
    return HeuristicClassifier()
