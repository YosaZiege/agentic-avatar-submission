"""Deterministic per-issue extraction, symbol diffing, and progress tracking."""

from __future__ import annotations

import ast
from typing import Literal

from pydantic import BaseModel, Field

from ..schemas.diagnostics import Diagnostic, FunctionSpan
from ..tools.static_analysis import STYLE_AND_DESIGN_CODES


class DetectedIssue(BaseModel):
    id: str
    title: str
    symbol: str | None = None
    lines: list[int] = Field(default_factory=list)
    codes: list[str] = Field(default_factory=list)
    kind: Literal["bug", "design"] = "bug"
    summary: str
    status: Literal["open", "fixed"] = "open"


def top_level_spans(code: str) -> list[FunctionSpan]:
    """Return spans for top-level functions and classes (importable symbols)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    spans: list[FunctionSpan] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            spans.append(
                FunctionSpan(
                    name=node.name,
                    start=node.lineno,
                    end=node.end_lineno or node.lineno,
                    kind="function",
                )
            )
        elif isinstance(node, ast.ClassDef):
            spans.append(
                FunctionSpan(
                    name=node.name,
                    start=node.lineno,
                    end=node.end_lineno or node.lineno,
                    kind="class",
                )
            )
    return spans


def _enclosing_top_span(line: int, spans: list[FunctionSpan]) -> FunctionSpan | None:
    """Return the top-level function or class span containing `line`."""
    for span in spans:
        if span.start <= line <= span.end:
            return span
    return None


def _short_title(symbol: str | None, diags: list[Diagnostic]) -> str:
    first = diags[0]
    msg = first.message
    if ":" in msg and first.code.startswith(("AST", "SOLID")):
        msg = msg.split(":", 1)[0]
    elif len(msg) > 44:
        msg = msg[:41].rstrip() + "..."
    return f"{symbol}: {msg}" if symbol else msg


def build_issues(
    code: str,
    diagnostics: list[Diagnostic],
    *,
    llm_speech: str | None = None,
    llm_lines: list[int] | None = None,
    llm_verdict: str = "bug",
) -> list[DetectedIssue]:
    """Group static diagnostics (or LLM findings) into distinct per-issue items."""
    spans = top_level_spans(code)

    if diagnostics:
        grouped: dict[str, tuple[FunctionSpan | None, list[Diagnostic]]] = {}
        for diag in sorted(diagnostics, key=lambda d: (d.line, d.code)):
            span = _enclosing_top_span(diag.line, spans)
            key = f"sym:{span.name}" if span else f"line:{diag.line}"
            if key not in grouped:
                grouped[key] = (span, [])
            grouped[key][1].append(diag)

        issues: list[DetectedIssue] = []
        for idx, (_, (span, diags)) in enumerate(grouped.items(), 1):
            codes = sorted({d.code for d in diags})
            lines = sorted({d.line for d in diags})
            is_design = all(c in STYLE_AND_DESIGN_CODES for c in codes)
            summary = "; ".join(d.message for d in diags[:2])
            issues.append(
                DetectedIssue(
                    id=f"issue-{idx}",
                    title=_short_title(span.name if span else None, diags),
                    symbol=span.name if span else None,
                    lines=lines,
                    codes=codes,
                    kind="design" if is_design else "bug",
                    summary=summary,
                )
            )
        return issues

    if llm_verdict == "clean" or not llm_speech:
        return []

    lines = sorted({n for n in (llm_lines or []) if n >= 1})[:6]
    span = _enclosing_top_span(lines[0], spans) if lines else None
    short = llm_speech.split(".")[0].strip()
    if len(short) > 48:
        short = short[:45].rstrip() + "..."
    title = f"{span.name}: {short}" if span else short
    return [
        DetectedIssue(
            id="issue-1",
            title=title,
            symbol=span.name if span else None,
            lines=lines,
            codes=[],
            kind="design" if llm_verdict == "design" else "bug",
            summary=llm_speech,
        )
    ]


def top_level_symbol_asts(code: str) -> dict[str, str]:
    """Map top-level public function/class names to their normalized AST dumps."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return {}
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out[node.name] = ast.dump(node, include_attributes=False)
    return out


def changed_symbols(before_code: str, after_code: str) -> list[str]:
    """Return top-level function/class names that were modified or added."""
    before = top_level_symbol_asts(before_code)
    after = top_level_symbol_asts(after_code)
    return [name for name, dump in after.items() if before.get(name) != dump]


def diagnostics_for_symbol(
    code: str, diagnostics: list[Diagnostic], symbol: str | None
) -> list[Diagnostic]:
    """Return diagnostics falling inside top-level `symbol` (or all if symbol is None)."""
    if symbol is None:
        return list(diagnostics)
    spans = top_level_spans(code)
    target = next((s for s in spans if s.name == symbol), None)
    if target is None:
        return []
    return [d for d in diagnostics if target.start <= d.line <= target.end]


def splice_single_symbol(original_code: str, fixed_code: str, target_symbol: str) -> str:
    """Replace ONLY `target_symbol` in `original_code` with its fixed version.

    Guarantees a single-issue Guided fix never accidentally modifies other
    functions/classes in the file, while preserving any new helper definitions
    (e.g. a strategy dict or base class) introduced for `target_symbol`.
    """
    orig_spans = top_level_spans(original_code)
    fix_spans = top_level_spans(fixed_code)
    orig_target = next((s for s in orig_spans if s.name == target_symbol), None)
    fix_target = next((s for s in fix_spans if s.name == target_symbol), None)
    if orig_target is None or fix_target is None:
        return fixed_code

    orig_lines = original_code.splitlines()
    fix_lines = fixed_code.splitlines()
    replacement = fix_lines[fix_target.start - 1 : fix_target.end]

    # Preserve any newly introduced top-level helpers referenced by `target_symbol`
    helper_blocks: list[str] = []
    try:
        orig_tree = ast.parse(original_code)
        fix_tree = ast.parse(fixed_code)
        orig_names = {
            n.name
            for n in orig_tree.body
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        } | {
            t.id
            for n in orig_tree.body
            if isinstance(n, ast.Assign)
            for t in n.targets
            if isinstance(t, ast.Name)
        }
        fix_target_node = next(
            (
                n
                for n in fix_tree.body
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and n.name == target_symbol
            ),
            None,
        )
        referenced = (
            {
                n.id
                for n in ast.walk(fix_target_node)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            }
            if fix_target_node is not None
            else set()
        )
        for node in fix_tree.body:
            names: set[str] = set()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = {node.name}
            elif isinstance(node, ast.Assign):
                names = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if names and (names & referenced) and not (names & orig_names) and target_symbol not in names:
                end = node.end_lineno or node.lineno
                helper_blocks.extend(fix_lines[node.lineno - 1 : end] + [""])
    except SyntaxError:
        pass

    spliced = (
        orig_lines[: orig_target.start - 1]
        + helper_blocks
        + replacement
        + orig_lines[orig_target.end :]
    )
    result = "\n".join(spliced) + "\n"
    try:
        ast.parse(result)
    except SyntaxError:
        return fixed_code
    return result


def refresh_issue_lines(issues: list[DetectedIssue], code: str, diagnostics: list[Diagnostic]) -> None:
    """Update line numbers on open issues after the user edits the file."""
    by_name = {s.name: s for s in top_level_spans(code)}
    for issue in issues:
        if issue.status == "fixed" or not issue.symbol:
            continue
        sym_diags = diagnostics_for_symbol(code, diagnostics, issue.symbol)
        if sym_diags:
            issue.lines = sorted({d.line for d in sym_diags})
        elif issue.symbol in by_name:
            issue.lines = [by_name[issue.symbol].start]
