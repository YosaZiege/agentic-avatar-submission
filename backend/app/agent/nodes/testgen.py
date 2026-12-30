"""Node 7: generate a regression test for the diagnosed defect."""

from __future__ import annotations

import ast
import textwrap

from ...core.structured import complete_json
from ...schemas.events import AgentEvent, EventKind, Expression, Panel, Provenance
from ..issues import changed_symbols, diagnostics_for_symbol
from ..outputs import TestsOutput
from ..prompts import TESTGEN_SYSTEM, testgen_user
from ..state import MentorState, RunContext
from .fix import _clean_code


def _top_level_symbols(code: str) -> list[str]:
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    return [
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        and not node.name.startswith("_")
    ]


def _ensure_pytest_functions(code: str) -> str:
    """Wrap bare top-level assertions inside `def test_regression():` if needed."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code

    has_test_fn = any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
        for node in tree.body
    )
    if has_test_fn:
        return code

    imports: list[str] = []
    body: list[str] = []
    for node in tree.body:
        segment = ast.get_source_segment(code, node) or ast.unparse(node)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imports.append(segment)
        else:
            body.append(segment)

    if not body:
        return code

    wrapped_body = textwrap.indent("\n".join(body), "    ")
    prefix = "\n".join(imports) + ("\n\n" if imports else "")
    return f"{prefix}def test_regression():\n{wrapped_body}\n"


def _ensure_main_imports(test_code: str, target_code: str) -> str:
    """Ensure every referenced top-level symbol from `main.py` is imported."""
    symbols = _top_level_symbols(target_code)
    if not symbols:
        return test_code
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return test_code

    imported_names: set[str] = set()
    imports_module_main = False
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for alias in n.names:
                if alias.name == "main":
                    imports_module_main = True
                imported_names.add(alias.asname or alias.name)
        elif isinstance(n, ast.ImportFrom) and n.module == "main":
            for alias in n.names:
                if alias.name == "*":
                    return test_code
                imported_names.add(alias.asname or alias.name)

    if imports_module_main:
        return test_code

    used_names = {
        n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }
    missing = [sym for sym in symbols if sym in used_names and sym not in imported_names]
    if not missing:
        return test_code
    return f"from main import {', '.join(missing)}\n{test_code}"


def _drop_original_tests(test_code: str) -> str:
    """Drop redundant `test_*original*` / `test_*buggy*` tests when positive tests exist."""
    try:
        tree = ast.parse(test_code)
    except SyntaxError:
        return test_code

    test_fns = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name.startswith("test_")
    ]
    bad_names = {
        fn.name
        for fn in test_fns
        if any(token in fn.name.lower() for token in ("original", "buggy", "before"))
    }
    if not bad_names or len(bad_names) == len(test_fns):
        return test_code

    kept: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in bad_names:
            continue
        segment = ast.get_source_segment(test_code, node) or ast.unparse(node)
        kept.append(segment)
    return "\n\n".join(kept) + "\n"


async def testgen_node(
    state: MentorState,
    ctx: RunContext,
    *,
    untrusted_attempt: bool = False,
) -> list[AgentEvent]:
    explanation = state.explanation.speech if state.explanation else "defect in the submitted code"
    verdict = state.explanation.verdict if state.explanation else "bug"
    target_code = state.fixed_code or state.code
    symbols = _top_level_symbols(target_code)
    modified = changed_symbols(state.code, target_code) if state.fixed_code else []
    scoped_diags = (
        [
            d
            for sym in modified
            for d in diagnostics_for_symbol(state.code, state.diagnostics, sym)
        ]
        if modified
        else state.diagnostics
    )
    output = await complete_json(
        ctx.llm,
        TestsOutput,
        TESTGEN_SYSTEM,
        testgen_user(
            state.code,
            explanation,
            state.fixed_code,
            verdict=verdict,
            symbols=symbols,
            focus_symbols=modified or None,
            diagnostics=scoped_diags or state.diagnostics,
            untrusted_attempt=untrusted_attempt,
        ),
        max_tokens=500,
    )
    test_code = _drop_original_tests(
        _ensure_main_imports(
            _ensure_pytest_functions(_clean_code(output.test_code)), target_code
        )
    )
    state.tests = test_code
    run_id = ctx.tracer.tool_run(
        "llm:testgen", {"provider": ctx.llm.name}, {"test_code": test_code}
    )
    state.run_ids["testgen"] = run_id
    return [
        AgentEvent(
            kind=EventKind.speech,
            speech=output.speech,
            expression=Expression.thinking,
            provenance=[Provenance(claim_id="tests", tool="llm:testgen", run_id=run_id)],
        ),
        AgentEvent(
            kind=EventKind.panel,
            panel=Panel(
                kind="test_report",
                title="Generated regression test",
                payload={"phase": "generated", "test_code": test_code},
            ),
        ),
    ]
