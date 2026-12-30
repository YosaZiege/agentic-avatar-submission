"""Classifier protocol, fallback and integration tests."""

from pathlib import Path

from app.agent.classifier import (
    CodeBERTClassifier,
    HeuristicClassifier,
    build_classifier,
)
from app.schemas.diagnostics import Diagnostic

SYNTAX = [Diagnostic(line=1, code="E999", message="SyntaxError", source="ast", severity="error")]
LINT = [Diagnostic(line=3, code="F401", message="unused import", source="ruff")]


def test_heuristic_syntax_error():
    result = HeuristicClassifier().classify("def broken(:", SYNTAX)
    assert result.label == "syntax_error"
    assert result.source == "heuristic"


def test_heuristic_lint():
    result = HeuristicClassifier().classify("import os\n", LINT)
    assert result.label == "lint_or_style"
    assert "1 static analysis" in (result.detail or "")


def test_heuristic_ast_boundary_not_syntax_error():
    boundary = [
        Diagnostic(
            line=8,
            code="AST005",
            message="Off-by-one loop",
            source="ast",
            severity="error",
        )
    ]
    result = HeuristicClassifier().classify("def f(x):\n    pass\n", boundary)
    assert result.label == "boundary"
    assert result.label != "syntax_error"


def test_heuristic_no_findings():
    result = HeuristicClassifier().classify("x = 1\n", [])
    assert result.label == "possible_logic_defect"


def test_build_classifier_falls_back_without_model(tmp_path: Path):
    classifier = build_classifier(tmp_path / "missing")
    assert isinstance(classifier, HeuristicClassifier)


def test_build_classifier_uses_adapter_when_present(tmp_path: Path):
    model_dir = tmp_path / "adapter"
    model_dir.mkdir()
    (model_dir / "labels.json").write_text('{"0": "clean", "1": "boundary"}')
    classifier = build_classifier(model_dir)
    assert isinstance(classifier, CodeBERTClassifier)


def test_codebert_falls_back_when_load_fails(tmp_path: Path):
    model_dir = tmp_path / "adapter"
    model_dir.mkdir()
    (model_dir / "labels.json").write_text('{"0": "clean"}')
    result = CodeBERTClassifier(model_dir).classify("x = 1\n", [])
    assert result.source == "heuristic"
    assert "Failed to load" in (result.detail or "") or "not installed" in (result.detail or "")


def test_pedagogical_hints():
    from app.agent.classifier import ClassifierResult

    assert "boundary" in (ClassifierResult(label="boundary", confidence=0.9, source="x").hint or "").lower()
    assert "solid" in (ClassifierResult(label="design_smell", confidence=0.9, source="x").hint or "").lower()


def test_codebert_reads_dynamic_base_model_metadata(tmp_path: Path):
    model_dir = tmp_path / "adapter"
    model_dir.mkdir()
    (model_dir / "labels.json").write_text('{"0": "clean", "1": "design_smell"}')
    (model_dir / "adapter_config.json").write_text('{"base_model_name_or_path": "microsoft/unixcoder-base"}')
    (model_dir / "metadata.json").write_text('{"base_model": "microsoft/unixcoder-base", "max_length": 320}')
    clf = CodeBERTClassifier(model_dir)
    # Trigger _load() without needing network (will fail load or succeed if cached, but must parse metadata)
    clf.classify("def ok():\n    return 1\n", [])
    assert clf.source == "unixcoder-lora"
    assert clf.max_length == 320
