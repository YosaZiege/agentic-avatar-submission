"""End-to-end graph test with a mock LLM, empty knowledge base and fake sandbox."""

from pathlib import Path

from app.agent.classifier import HeuristicClassifier
from app.agent.graph import MentorGraph
from app.agent.state import RunContext
from app.core.llm import MockLLM
from app.core.rag import KnowledgeBase
from app.core.tracing import Tracer
from app.schemas.events import EventKind
from app.tools.sandbox import SandboxResult
from app.tools.sandbox import TestResult as SandboxTest

BUGGY = (
    "def append_item(value, items=[]):\n"
    "    items.append(value)\n"
    "    return items\n"
)


class FakeSandbox:
    image = "fake"

    def __init__(
        self, before_ok: bool = False, after_ok: bool = True, timed_out: bool = False
    ) -> None:
        self.before_ok = before_ok
        self.after_ok = after_ok
        self.timed_out = timed_out
        self.calls: list[bool] = []

    async def run_tests(self, code: str, test_code: str) -> SandboxResult:
        # First call is "before" (buggy code), second is "after" (fix).
        ok = self.before_ok if not self.calls else self.after_ok
        self.calls.append(ok)
        if self.timed_out:
            return SandboxResult(ok=False, timed_out=True)
        if ok:
            return SandboxResult(ok=True, passed=1, tests=[SandboxTest(name="t", outcome="passed")])
        return SandboxResult(
            ok=False,
            failed=1,
            tests=[SandboxTest(name="t", outcome="failed", message="assert [1] == [1, 2]")],
        )


async def _collect(tmp_path: Path, sandbox: FakeSandbox) -> list:
    ctx = RunContext(
        llm=MockLLM(),
        kb=KnowledgeBase(tmp_path / "chroma", "test"),
        sandbox=sandbox,
        tracer=Tracer("test-session", tmp_path / "traces"),
        classifier=HeuristicClassifier(),
    )
    graph = MentorGraph(ctx)
    return [event async for event in graph.stream(BUGGY)]


async def test_graph_reaches_verified_fix(tmp_path: Path):
    sandbox = FakeSandbox(before_ok=False, after_ok=True)
    events = await _collect(tmp_path, sandbox)

    kinds = {e.kind for e in events}
    assert EventKind.speech in kinds
    assert EventKind.panel in kinds

    panels = [e.panel.kind for e in events if e.panel]
    assert "diagnostics" in panels
    assert "classifier" in panels
    assert "diff" in panels
    assert panels.count("test_report") >= 3  # generated + before + after

    final_speeches = [e.speech for e in events if e.speech]
    assert any("Verified" in s for s in final_speeches)
    assert sandbox.calls == [False, True]

    trace = (tmp_path / "traces" / "test-session.jsonl").read_text()
    assert "sandbox:before" in trace
    assert "sandbox:after" in trace


async def test_graph_warns_when_test_does_not_capture_bug(tmp_path: Path):
    sandbox = FakeSandbox(before_ok=True, after_ok=True)
    events = await _collect(tmp_path, sandbox)
    assert any("does not capture the bug" in (e.speech or "") for e in events)


async def test_graph_halts_on_syntax_error(tmp_path: Path):
    ctx = RunContext(
        llm=MockLLM(),
        kb=KnowledgeBase(tmp_path / "chroma", "test"),
        sandbox=FakeSandbox(),
        tracer=Tracer("syntax-session", tmp_path / "traces"),
        classifier=HeuristicClassifier(),
    )
    graph = MentorGraph(ctx)
    events = [event async for event in graph.stream("def broken(:\n    pass\n")]
    assert events[0].kind == EventKind.status
    assert any(e.kind == EventKind.speech and "can't parse" in (e.speech or "") for e in events)
    assert not any(e.panel and e.panel.kind == "diff" for e in events)


async def test_graph_reports_timeout_without_claiming_success(tmp_path: Path):
    """An infinite loop in the tests must never be reported as a verified fix."""
    events = await _collect(tmp_path, FakeSandbox(timed_out=True))
    speeches = [e.speech or "" for e in events]
    assert any("timed out" in s for s in speeches)
    assert not any("Verified" in s for s in speeches)


async def test_graph_survives_node_exception(tmp_path: Path):
    async def boom(state, ctx):
        raise RuntimeError("kaboom")

    ctx = RunContext(
        llm=MockLLM(),
        kb=KnowledgeBase(tmp_path / "chroma", "test"),
        sandbox=FakeSandbox(),
        tracer=Tracer("boom-session", tmp_path / "traces"),
        classifier=HeuristicClassifier(),
    )
    graph = MentorGraph(ctx, nodes=[boom])
    events = [event async for event in graph.stream(BUGGY)]
    assert any(e.kind == EventKind.error and "kaboom" in (e.error or "") for e in events)
    assert events[-1].kind == EventKind.status and events[-1].status == "done"


def test_testgen_guards_wrap_asserts_and_add_imports():
    from app.agent.nodes.testgen import (
        _drop_original_tests,
        _ensure_main_imports,
        _ensure_pytest_functions,
    )

    wrapped = _ensure_pytest_functions("from main import f\nassert f(1) == 2\n")
    assert "def test_regression():" in wrapped

    imported = _ensure_main_imports("def test_f():\n    assert f(1) == 2\n", "def f(x):\n    return x + 1\n")
    assert imported.startswith("from main import f")

    partial_import = _ensure_main_imports(
        "from main import a\ndef test_both():\n    assert a() == 1 and b() == 2\n",
        "def a():\n    return 1\ndef b():\n    return 2\n",
    )
    assert "from main import b" in partial_import

    from app.agent.issues import build_issues, changed_symbols
    from app.tools.static_analysis import analyze

    two_bugs = (
        "def append_item(v, items=[]):\n    items.append(v)\n    return items\n\n"
        "def total(vals):\n    s = 0\n    for i in range(len(vals) + 1):\n        s += vals[i]\n    return s\n"
    )
    issues = build_issues(two_bugs, analyze(two_bugs))
    assert len(issues) >= 1
    assert any(i.symbol == "total" for i in issues)
    one_fixed = two_bugs.replace("items=[]", "items=None")
    assert changed_symbols(two_bugs, one_fixed) == ["append_item"]

    cleaned = _drop_original_tests(
        "from main import f\ndef test_original():\n    assert False\ndef test_fixed():\n    assert f(1) == 2\n"
    )
    assert "test_original" not in cleaned
    assert "test_fixed" in cleaned


async def test_graph_halts_cleanly_on_clean_code(tmp_path: Path):
    clean_llm = MockLLM(
        {
            "ExplainOutput": {
                "verdict": "clean",
                "speech": "Code looks clean.",
                "concepts": [],
                "severity": "low",
                "focus_lines": [],
            }
        }
    )
    ctx = RunContext(
        llm=clean_llm,
        kb=KnowledgeBase(tmp_path / "chroma", "test"),
        sandbox=FakeSandbox(),
        tracer=Tracer("clean-session", tmp_path / "traces"),
        classifier=HeuristicClassifier(),
    )
    graph = MentorGraph(ctx)
    events = [event async for event in graph.stream("def inc(x):\n    return x + 1\n")]
    assert any(
        e.provenance and e.provenance[0].claim_id == "clean" for e in events
    )
    assert not any(e.panel and e.panel.kind == "diff" for e in events)


def test_v5_helpers_inverted_tests_and_splice_with_helpers():
    from app.agent.issues import DetectedIssue, splice_single_symbol
    from app.agent.nodes.verify import inverted_tests, is_design_change
    from app.agent.state import MentorState

    before = SandboxResult(
        ok=False,
        passed=1,
        failed=1,
        tests=[
            SandboxTest(name="test_main.py::test_append_item", outcome="passed"),
            SandboxTest(name="test_main.py::test_total", outcome="failed"),
        ],
    )
    after = SandboxResult(
        ok=False,
        passed=1,
        failed=1,
        tests=[
            SandboxTest(name="test_main.py::test_append_item", outcome="failed"),
            SandboxTest(name="test_main.py::test_total", outcome="passed"),
        ],
    )
    assert inverted_tests(before, after) == ["test_main.py::test_append_item"]

    state = MentorState(
        code="x = 1\n",
        issues=[
            DetectedIssue(id="issue-1", title="Cart", symbol="Cart", kind="bug", summary="bug"),
            DetectedIssue(
                id="issue-2",
                title="DiscountService",
                symbol="DiscountService",
                kind="design",
                summary="ocp",
            ),
        ],
    )
    assert is_design_change(state, ["DiscountService"]) is True
    assert is_design_change(state, ["Cart"]) is False
    assert is_design_change(state, ["Cart", "DiscountService"]) is False

    orig = (
        "def keep_bug(vals):\n    return vals[len(vals)]\n\n"
        "class Discount:\n    def calc(self, kind, p):\n        return p\n"
    )
    fixed = (
        "RATES = {'vip': 0.8}\n\n"
        "def keep_bug(vals):\n    return 0\n\n"
        "class Discount:\n    def calc(self, kind, p):\n        return p * RATES.get(kind, 1.0)\n"
    )
    spliced = splice_single_symbol(orig, fixed, "Discount")
    assert "vals[len(vals)]" in spliced
    assert "RATES = {'vip': 0.8}" in spliced
    assert "RATES.get" in spliced
