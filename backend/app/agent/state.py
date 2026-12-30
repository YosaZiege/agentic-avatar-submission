"""Graph state and per-run dependencies."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..core.llm import LLMProvider
from ..core.rag import KnowledgeBase
from ..core.tracing import Tracer
from ..schemas.diagnostics import Diagnostic, FunctionSpan
from ..schemas.events import Citation
from ..tools.sandbox import SandboxResult
from .classifier import Classifier, ClassifierResult
from .issues import DetectedIssue
from .outputs import ExplainOutput


@dataclass
class RunContext:
    llm: LLMProvider
    kb: KnowledgeBase
    sandbox: object  # Sandbox protocol (async run_tests)
    tracer: Tracer
    classifier: Classifier


@dataclass
class MentorState:
    code: str
    filename: str = "main.py"
    diagnostics: list[Diagnostic] = field(default_factory=list)
    spans: list[FunctionSpan] = field(default_factory=list)
    classifier: ClassifierResult | None = None
    citations: list[Citation] = field(default_factory=list)
    explanation: ExplainOutput | None = None
    issues: list[DetectedIssue] = field(default_factory=list)
    active_issue_id: str | None = None
    fixed_code: str | None = None
    tests: str | None = None
    before: SandboxResult | None = None
    after: SandboxResult | None = None
    run_ids: dict[str, str] = field(default_factory=dict)
    halted: bool = False
