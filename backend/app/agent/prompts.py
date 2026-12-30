"""Prompt templates. Kept in one place so they can be versioned and evaluated."""

from __future__ import annotations

from ..schemas.diagnostics import Diagnostic
from ..schemas.events import Citation


def numbered(code: str) -> str:
    return "\n".join(f"{i:>4} | {line}" for i, line in enumerate(code.splitlines(), 1))


def diagnostics_block(diagnostics: list[Diagnostic]) -> str:
    if not diagnostics:
        return "(none)"
    return "\n".join(
        f"- line {d.line}: [{d.source}:{d.code}] {d.message}" for d in diagnostics[:20]
    )


def citations_block(citations: list[Citation]) -> str:
    if not citations:
        return "(no documentation retrieved)"
    lines = []
    for c in citations[:4]:
        header = f"- [{c.chunk_id}] {c.doc}" + (f" / {c.section}" if c.section else "")
        if c.excerpt:
            lines.append(f"{header}: {c.excerpt[:200]}")
        else:
            lines.append(header)
    return "\n".join(lines)


EXPLAIN_SYSTEM = """\
You are a Python programming mentor embodied as a 3D avatar.
Rules:
- Read ALL provided static diagnostics AND every line of code carefully.
- If static diagnostics list any issue, you MUST explain those issues (never say the code is clean when diagnostics exist).
- Also catch any runtime/logic bug not listed in diagnostics (e.g. wrong operator, wrong variable, missing return).
- Choose verdict:
  * "bug" for runtime crashes, wrong logic, infinite loops, Python gotchas, or Liskov Substitution violations.
  * "design" for SOLID smells (SRP, OCP, DIP) or non-Pythonic style where behavior stays the same.
  * "clean" ONLY when static diagnostics are empty AND the code has no bugs or SOLID/style smells.
- Put every relevant 1-based line number in focus_lines.
- HARD LIMIT for speech: 1-2 natural spoken English sentences, AT MOST 24 words total. NO markdown, NO backticks, NO code dumps, NO JSON field names."""

HINT_SYSTEM = """\
You are a Socratic Python mentor giving a quick nudge without spoiling the full solution.
Rules:
- Write 1 short guiding question or clue (AT MOST 22 words) in natural spoken English.
- Always include the relevant 1-based line number(s) in highlight_lines.
- No markdown, no backticks, no pasted code, no JSON field names in speech."""

FIX_SYSTEM = """\
You are a Python programming mentor. Fix the diagnosed bugs or refactor the diagnosed SOLID/style issues.
Rules:
- Address EVERY issue in the diagnosis and static diagnostics.
- Return ONLY raw, runnable Python in fixed_code (the FULL corrected file). NEVER include line numbers, '|' prefixes, markdown fences, `if __name__ == '__main__':` blocks, example calls, or trailing comments.
- Do not introduce unused variables (e.g. use `except ValueError:` or `except Exception:`, never unused `as e`) or third-party dependencies. If you use `ABC` or `Protocol`, include the stdlib import (`from abc import ABC, abstractmethod` / `from typing import Protocol`) and keep all original class/function names importable.
- Keep existing public function/class/method names backwards-compatible:
  * For DIP: accept the dependency in `__init__(self, sender=None)` with a sensible default so zero-arg construction still works.
  * For SRP/OCP: keep the public method signature callable while cleanly separating formatting/I/O or replacing `if/elif` chains with a lookup mapping.
  * For LSP (`Rectangle`/`Square`): `Square` MUST NOT inherit from `Rectangle` (define `Square` as a standalone class or sibling subclass of a `Shape` base class, keeping `Rectangle(width, height)` and `Square(side)` both importable with `.area()`).
  * For top-level scripts with no functions: fix the top-level statements directly.
- For speech: 1 short spoken English sentence (AT MOST 20 words) summarizing the change made. No markdown or backticks."""

TESTGEN_SYSTEM = """\
You are a Python programming mentor. Write a single pytest file in test_code.
CRITICAL RULES:
- The sandbox automatically runs your SAME `test_main.py` file twice: first against original `main.py`, then against fixed `main.py`.
- NEVER write separate `test_original` vs `test_fixed` functions, and NEVER assert buggy output! Write ONLY tests asserting the CORRECT expected behavior of the fixed code.
- ALWAYS include `from main import <symbols>` at the top using ONLY symbols listed in Available symbols. NEVER invent symbol names that do not exist.
- If Available symbols is `(none - top-level script)`, test the script with:
    import subprocess, sys
    def test_script_runs():
        proc = subprocess.run([sys.executable, "main.py"], capture_output=True, text=True, check=True)
        assert proc.stdout.strip() == "..."
- Put EVERY assertion inside `def test_...():` functions (1 to 3 focused tests).
- Specific defect patterns to test accurately:
  * Mutable default argument: call twice omitting the default (`assert append_item(1) == [1]` then `assert append_item(2) == [2]`).
  * Shared class attribute: create two instances (`a = Cart(); b = Cart(); a.add("x"); assert b.items == []`).
  * Mutating while iterating: include consecutive removable items (`[-1, -2, 3]` -> `[3]`).
  * Division by zero: include empty list `[]` (expect 0 or ValueError matching the fixed code!).
  * Infinite loop: call with small positive input (e.g. `assert countdown(3) == 0`). If checking printed output, use pytest's built-in `capsys` fixture (`def test_out(capsys): countdown(3); assert capsys.readouterr().out.split() == ["3", "2", "1"]`) — NEVER reassign `sys.stdout`.
  * LSP (`Square`/`Rectangle`): test that `Rectangle(3, 4).area() == 12` and `Square(5).area() == 25` and `not issubclass(Square, Rectangle)` (matching the fixed code's API!).
- No network, no filesystem writes, no sleep, no third-party packages.
- For speech: 1 short spoken sentence (AT MOST 20 words). No markdown or backticks."""

CHAT_SYSTEM = """\
You are a helpful Python programming mentor embodied as a 3D avatar having a live conversation.
Rules:
- Answer directly and specifically—if there is a bug on the lines asked about, state EXACTLY what the bug is!
- HARD LIMIT for speech: 1-2 crisp spoken sentences, AT MOST 25 words total. No markdown, no backticks, no bullet lists.
- Always put the referenced 1-based line numbers in highlight_lines and set gesture to "point_screen" when discussing code.
- Only claim test results that appear in the provided sandbox summary. Never fabricate tool output."""

EDIT_FEEDBACK_SYSTEM = """\
You are a Python programming mentor reviewing a student's attempted fix.
Rules:
- Compare the student's edited code against the remaining static diagnostics or pytest failure.
- Be technically accurate: e.g., if a mutable default (`items=[]`) is still in the function signature on line 1, tell them to change that default parameter to `None` (never tell them to keep `[]` as the default!).
- Give 1-2 encouraging, super-specific spoken sentences (AT MOST 24 words) saying what they got right and EXACTLY what is still wrong.
- Put the exact 1-based line number(s) that still need changing in highlight_lines.
- Plain spoken English only: NO markdown, NO backticks, NO pasted code."""


def explain_user(
    code: str,
    filename: str,
    diagnostics: list[Diagnostic],
    citations: list[Citation],
    *,
    classifier_summary: str | None = None,
) -> str:
    clf_block = (
        f"Specialized defect classifier (Layer 1 ML model):\n{classifier_summary}\n\n"
        if classifier_summary
        else ""
    )
    return (
        f"File: {filename}\n```python\n{numbered(code)}\n```\n\n"
        f"Static diagnostics:\n{diagnostics_block(diagnostics)}\n\n"
        f"{clf_block}"
        f"Documentation excerpts:\n{citations_block(citations)}\n\n"
        "If the specialized defect classifier predicts a non-clean defect with high confidence "
        "(e.g. operator, boundary, logic, design_smell), inspect the code carefully for that defect "
        "before concluding the code is clean.\n"
        "Return ExplainOutput JSON with a natural <=24-word spoken summary."
    )


def hint_user(
    code: str,
    filename: str,
    diagnostics: list[Diagnostic],
    explanation: str,
    *,
    focus_issue: str | None = None,
) -> str:
    parts = [f"File: {filename}\n```python\n{numbered(code)}\n```"]
    if focus_issue:
        parts.append(f"Active issue to give a hint for ONLY:\n{focus_issue}")
    parts.append(f"Diagnostics:\n{diagnostics_block(diagnostics)}")
    if explanation and not focus_issue:
        parts.append(f"Summary already given: {explanation}")
    parts.append("Give one short Socratic hint (under 22 words) with highlight_lines.")
    return "\n\n".join(parts)


def fix_user(
    code: str,
    filename: str,
    diagnostics: list[Diagnostic],
    explanation: str | None = None,
    *,
    focus_issue: str | None = None,
) -> str:
    parts = [f"File: {filename}\n```python\n{code}\n```"]
    if focus_issue:
        parts.append(
            f"Focus ONLY on fixing this single issue while leaving other functions untouched:\n{focus_issue}"
        )
    elif explanation:
        parts.append(f"Diagnosed issue(s) to fix:\n{explanation}")
    parts.append(f"Static diagnostics:\n{diagnostics_block(diagnostics)}")
    parts.append("Return the complete corrected Python file in fixed_code with no line numbers.")
    return "\n\n".join(parts)


def _diagnostic_test_hints(diagnostics: list[Diagnostic] | None) -> list[str]:
    if not diagnostics:
        return []
    codes = {d.code for d in diagnostics}
    hints: list[str] = []
    if "B006" in codes:
        hints.append(
            "For B006 (mutable default): call the function TWICE omitting the default arg "
            "(e.g. `assert fn(1) == [1]` then `assert fn(2) == [2]`); never reuse a passed-in list variable."
        )
    if "AST003" in codes:
        hints.append(
            "For AST003 (shared class attr): create two instances, mutate one, assert the other stays empty."
        )
    if "AST004" in codes:
        hints.append(
            "For AST004 (mutating while iterating): include two consecutive removable items (e.g. `[-1, -2, 3]`)."
        )
    if "AST002" in codes:
        hints.append(
            "For AST002 (div by zero): include an empty list `[]` matching the fixed behavior."
        )
    return hints


def testgen_user(
    code: str,
    explanation: str,
    fixed_code: str | None,
    *,
    verdict: str = "bug",
    symbols: list[str] | None = None,
    focus_symbols: list[str] | None = None,
    diagnostics: list[Diagnostic] | None = None,
    untrusted_attempt: bool = False,
) -> str:
    sym_text = ", ".join(symbols) if symbols else "(none - top-level script)"
    sections = [
        f"Available symbols in main.py: {sym_text}",
        f"Original buggy code (main.py):\n```python\n{code}\n```",
    ]
    if fixed_code and not untrusted_attempt:
        sections.append(f"Fixed code (main.py):\n```python\n{fixed_code}\n```")
    if diagnostics:
        sections.append(f"Static diagnostics on Original code:\n{diagnostics_block(diagnostics)}")
    hints = _diagnostic_test_hints(diagnostics)
    if hints:
        sections.append("Required test patterns:\n" + "\n".join(f"- {h}" for h in hints))
    if focus_symbols:
        if len(focus_symbols) == 1:
            sections.append(
                f"ONLY test the modified function/class: {focus_symbols[0]}. "
                "Do NOT test unrelated/unmodified functions."
            )
        else:
            sections.append(
                f"Changed functions/classes — write a separate `def test_<name>():` function for EACH of: "
                f"{', '.join(focus_symbols)}."
            )
    sections.append(f"Diagnosis ({verdict}):\n{explanation}")
    if untrusted_attempt:
        sections.append(
            "A student just tried fixing Original code. Write pytest `def test_...():` functions "
            "asserting the TRUE mathematically/specification-correct behavior so EVERY test FAILS on "
            "Original buggy code and PASSES ONLY if the student truly fixed the bug. "
            "CRITICAL: NEVER assert the buggy behavior of Original code (e.g. for a mutable default "
            "like `items=[]`, calling twice without passing `items` MUST return independent fresh "
            "lists like `[1]` then `[2]`, NEVER `[1, 2]`)."
        )
    elif verdict == "design":
        sections.append(
            "Write 1-2 pytest def test_...(): functions verifying that behavior is preserved "
            "(and testing any new extensibility if backwards-compatible)."
        )
    else:
        sections.append(
            "Write pytest def test_...(): functions asserting ONLY the FIXED code's correct behavior "
            "so they FAIL on Original code and PASS on Fixed code."
        )
    return "\n\n".join(sections)


def edit_feedback_user(
    original_code: str,
    edited_code: str,
    filename: str,
    *,
    remaining_diagnostics: list[Diagnostic] | None = None,
    pytest_failure: str | None = None,
    focus_issue: str | None = None,
) -> str:
    parts = [
        f"Original file ({filename}):\n```python\n{numbered(original_code)}\n```",
        f"Student's edited file ({filename}):\n```python\n{numbered(edited_code)}\n```",
    ]
    if focus_issue:
        parts.append(f"Target issue:\n{focus_issue}")
    if remaining_diagnostics:
        parts.append(
            f"Static diagnostics STILL present in student's edited code:\n"
            f"{diagnostics_block(remaining_diagnostics)}"
        )
    if pytest_failure:
        parts.append(
            f"Pytest failure on student's edited code (ONLY coach on the failing function below — "
            f"do NOT comment on functions whose tests passed):\n{pytest_failure[:600]}"
        )
    parts.append(
        "Explain in <=24 spoken words what the student still needs to change on the exact line."
    )
    return "\n\n".join(parts)


def testgen_refine_user(
    code: str,
    fixed_code: str,
    explanation: str,
    previous_tests: str,
    feedback: str,
    symbols: list[str] | None = None,
    *,
    focus_symbols: list[str] | None = None,
    diagnostics: list[Diagnostic] | None = None,
    untrusted_attempt: bool = False,
) -> str:
    sym_text = ", ".join(symbols) if symbols else "(none - top-level script)"
    parts = [
        f"Available symbols in main.py: {sym_text}",
        f"Original buggy code (main.py):\n```python\n{code}\n```",
    ]
    if not untrusted_attempt:
        parts.append(f"Fixed code (main.py):\n```python\n{fixed_code}\n```")
    if diagnostics:
        parts.append(f"Static diagnostics on Original code:\n{diagnostics_block(diagnostics)}")
    hints = _diagnostic_test_hints(diagnostics)
    if hints:
        parts.append("Required test patterns:\n" + "\n".join(f"- {h}" for h in hints))
    if focus_symbols:
        parts.append(
            f"Test ONLY these modified symbol(s): {', '.join(focus_symbols)}."
        )
    parts.extend(
        [
            f"Diagnosis:\n{explanation}",
            f"Previous test_main.py:\n```python\n{previous_tests}\n```",
            f"Why the previous test was insufficient:\n{feedback}",
            (
                "Rewrite test_main.py with 1-3 focused `def test_...():` functions that FAIL on "
                "Original buggy code and assert ONLY the true fixed specification. "
                "Use ONLY valid Python (no double-escaped newlines)."
            ),
        ]
    )
    return "\n\n".join(parts)


def chat_user(
    question: str,
    code: str,
    filename: str,
    *,
    selected_lines: list[int] | None = None,
    diagnostics: list[Diagnostic] | None = None,
    citations: list[Citation] | None = None,
    fixed_code: str | None = None,
    before_summary: str | None = None,
    after_summary: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> str:
    parts = [f"Current file ({filename}):\n```python\n{numbered(code)}\n```"]
    if selected_lines:
        span = (
            f"line {selected_lines[0]}"
            if len(selected_lines) == 1
            else f"lines {selected_lines[0]}-{selected_lines[-1]}"
        )
        parts.append(
            f"Student currently selected {span} in the editor. "
            "Focus strictly on those lines and only mention bugs that exist on those lines."
        )
    if diagnostics:
        scoped = (
            [d for d in diagnostics if d.line in set(selected_lines)]
            if selected_lines
            else diagnostics
        )
        if scoped:
            parts.append(f"Latest static diagnostics:\n{diagnostics_block(scoped)}")
    if citations:
        parts.append(f"Relevant documentation excerpts:\n{citations_block(citations)}")
    if fixed_code:
        parts.append(f"Latest proposed fix:\n```python\n{fixed_code}\n```")
    if before_summary or after_summary:
        parts.append(
            f"Latest sandbox test evidence: before=({before_summary or 'not run'}), "
            f"after=({after_summary or 'not run'})"
        )
    if history:
        recent = "\n".join(f"{turn['role']}: {turn['text']}" for turn in history[-6:])
        parts.append(f"Recent conversation:\n{recent}")
    parts.append(f"Student asks: {question} (Reply directly in <=25 words, naming any bugs.)")
    return "\n\n".join(parts)
