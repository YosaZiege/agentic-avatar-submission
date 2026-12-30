"""Static analysis: normalize ruff + deterministic Python AST checks into shared diagnostics."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from ..schemas.diagnostics import Diagnostic, FunctionSpan

STYLE_AND_DESIGN_CODES = {
    "E711",
    "E721",
    "E722",
    "SOLID-SRP",
    "SOLID-OCP",
    "SOLID-DIP",
}


def function_spans(code: str) -> list[FunctionSpan]:
    tree = ast.parse(code)
    spans: list[FunctionSpan] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            spans.append(
                FunctionSpan(name=node.name, start=node.lineno, end=node.end_lineno or node.lineno)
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


def syntax_error(code: str) -> Diagnostic | None:
    try:
        ast.parse(code)
    except SyntaxError as exc:
        return Diagnostic(
            line=exc.lineno or 1,
            col=exc.offset or 0,
            code="E999",
            message=f"SyntaxError: {exc.msg}",
            source="ast",
            severity="error",
        )
    return None


def _ruff_command() -> list[str] | None:
    exe = shutil.which("ruff")
    if exe:
        return [exe]
    try:
        subprocess.run(
            [sys.executable, "-m", "ruff", "--version"],
            check=True,
            capture_output=True,
            timeout=10,
        )
        return [sys.executable, "-m", "ruff"]
    except (subprocess.SubprocessError, OSError):
        return None


def run_ruff(code: str) -> list[Diagnostic]:
    cmd = _ruff_command()
    if cmd is None:
        return []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snippet.py"
        path.write_text(code, encoding="utf-8")
        proc = subprocess.run(
            [*cmd, "check", "--select", "E,F,B", "--output-format", "json", "--no-cache", str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    try:
        raw = json.loads(proc.stdout or "[]")
    except json.JSONDecodeError:
        return []
    diagnostics: list[Diagnostic] = []
    for item in raw:
        location = item.get("location") or {}
        diagnostics.append(
            Diagnostic(
                line=int(location.get("row", 1)),
                col=int(location.get("column", 0)),
                code=item.get("code") or "RUFF",
                message=item.get("message", ""),
                source="ruff",
                severity="warning",
            )
        )
    return diagnostics


def _names_in(node: ast.AST) -> set[str]:
    return {
        n.id
        for n in ast.walk(node)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }


def _assigned_or_mutated_names(stmts: list[ast.stmt]) -> set[str]:
    touched: set[str] = set()
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
                touched.add(node.id)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
            ):
                touched.add(node.func.value.id)
    return touched


def _has_exit_stmt(stmts: list[ast.stmt]) -> bool:
    for stmt in stmts:
        for node in ast.walk(stmt):
            if isinstance(node, (ast.Break, ast.Return, ast.Raise)):
                return True
    return False


def _len_arg_name(node: ast.AST) -> str | None:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "len"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.Name)
    ):
        return node.args[0].id
    return None


def _is_range_len_plus_one(node: ast.AST) -> str | None:
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "range"
        and len(node.args) == 1
        and isinstance(node.args[0], ast.BinOp)
        and isinstance(node.args[0].op, ast.Add)
    ):
        left, right = node.args[0].left, node.args[0].right
        if isinstance(right, ast.Constant) and right.value == 1:
            return _len_arg_name(left)
        if isinstance(left, ast.Constant) and left.value == 1:
            return _len_arg_name(right)
    return None


def _self_assigned_attrs(fn: ast.FunctionDef) -> set[str]:
    attrs: set[str] = set()
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.ctx, ast.Store)
            and isinstance(node.value, ast.Name)
            and node.value.id == "self"
        ):
            attrs.add(node.attr)
    return attrs


def _eq_var_const(test: ast.expr) -> str | None:
    if (
        isinstance(test, ast.Compare)
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
    ):
        left, right = test.left, test.comparators[0]
        if isinstance(left, ast.Name) and isinstance(right, ast.Constant):
            return left.id
        if isinstance(right, ast.Name) and isinstance(left, ast.Constant):
            return right.id
    return None


def _ast_checks(code: str) -> list[Diagnostic]:
    """Deterministic Python bug & SOLID pattern checks beyond ruff."""
    tree = ast.parse(code)
    findings: list[Diagnostic] = []
    defined_classes: dict[str, ast.ClassDef] = {
        node.name: node for node in tree.body if isinstance(node, ast.ClassDef)
    }

    for node in ast.walk(tree):
        # AST001: while loop whose condition variables never change and never breaks/returns
        if isinstance(node, ast.While) and not _has_exit_stmt(node.body):
            cond_names = _names_in(node.test)
            touched = _assigned_or_mutated_names(node.body)
            if cond_names and not (cond_names & touched):
                findings.append(
                    Diagnostic(
                        line=node.lineno,
                        code="AST001",
                        message=(
                            f"Possible infinite loop: {', '.join(sorted(cond_names))} "
                            "is never updated inside the while body"
                        ),
                        source="ast",
                        severity="error",
                    )
                )

        # AST004: mutating a collection while iterating directly over it
        if isinstance(node, ast.For) and isinstance(node.iter, ast.Name):
            seq = node.iter.id
            for sub in ast.walk(node):
                if (
                    isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Attribute)
                    and isinstance(sub.func.value, ast.Name)
                    and sub.func.value.id == seq
                    and sub.func.attr in {"remove", "pop", "append", "insert", "clear"}
                ):
                    findings.append(
                        Diagnostic(
                            line=sub.lineno,
                            code="AST004",
                            message=f"Mutating '{seq}' via .{sub.func.attr}() while iterating over it skips elements",
                            source="ast",
                            severity="warning",
                        )
                    )
                    break

        # AST005: range(len(seq) + 1) indexing seq[i]
        if isinstance(node, ast.For):
            seq = _is_range_len_plus_one(node.iter)
            if seq is not None:
                indexed = any(
                    isinstance(sub, ast.Subscript)
                    and isinstance(sub.value, ast.Name)
                    and sub.value.id == seq
                    for sub in ast.walk(node)
                )
                if indexed:
                    findings.append(
                        Diagnostic(
                            line=node.lineno,
                            code="AST005",
                            message=f"Off-by-one loop: range(len({seq}) + 1) causes IndexError when indexing '{seq}'",
                            source="ast",
                            severity="error",
                        )
                    )

        # AST002: unguarded division by len(x) inside a function
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            has_guard = any(isinstance(sub, (ast.If, ast.Try)) for sub in ast.walk(node))
            if not has_guard:
                for sub in ast.walk(node):
                    if isinstance(sub, ast.BinOp) and isinstance(sub.op, (ast.Div, ast.FloorDiv)):
                        seq = _len_arg_name(sub.right)
                        if seq is not None:
                            findings.append(
                                Diagnostic(
                                    line=sub.lineno,
                                    code="AST002",
                                    message=f"Unguarded division by len({seq}) raises ZeroDivisionError when empty",
                                    source="ast",
                                    severity="warning",
                                )
                            )
                            break

        # SOLID-OCP: if/elif/elif chain switching on 3+ constants of the same variable
        if isinstance(node, ast.If):
            var = _eq_var_const(node.test)
            if var is not None:
                branches = 1
                cur = node
                while len(cur.orelse) == 1 and isinstance(cur.orelse[0], ast.If):
                    cur = cur.orelse[0]
                    if _eq_var_const(cur.test) == var:
                        branches += 1
                    else:
                        break
                if branches >= 3:
                    findings.append(
                        Diagnostic(
                            line=node.lineno,
                            code="SOLID-OCP",
                            message=(
                                f"Open/Closed smell: {branches}-way if/elif dispatch on '{var}' "
                                "can be replaced by a strategy mapping"
                            ),
                            source="ast",
                            severity="info",
                        )
                    )

    # Class-level checks (AST003, SOLID-LSP, SOLID-SRP, SOLID-DIP)
    _MUTATING_METHODS = {
        "append",
        "extend",
        "insert",
        "remove",
        "pop",
        "clear",
        "add",
        "discard",
        "update",
        "setdefault",
        "popitem",
        "sort",
        "reverse",
    }
    for cls in defined_classes.values():
        mutated_self_attrs: set[str] = set()
        for sub in ast.walk(cls):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Attribute)
                and sub.func.attr in _MUTATING_METHODS
                and isinstance(sub.func.value, ast.Attribute)
                and isinstance(sub.func.value.value, ast.Name)
                and sub.func.value.value.id == "self"
            ):
                mutated_self_attrs.add(sub.func.value.attr)
            elif isinstance(sub, ast.Subscript) and isinstance(sub.ctx, (ast.Store, ast.Del)):
                if (
                    isinstance(sub.value, ast.Attribute)
                    and isinstance(sub.value.value, ast.Name)
                    and sub.value.value.id == "self"
                ):
                    mutated_self_attrs.add(sub.value.attr)
            elif (
                isinstance(sub, ast.AugAssign)
                and isinstance(sub.target, ast.Attribute)
                and isinstance(sub.target.value, ast.Name)
                and sub.target.value.id == "self"
            ):
                mutated_self_attrs.add(sub.target.attr)

        # AST003: mutable class attribute shared across instances
        # Ignore read-only non-empty class lookup tables (e.g. RATES = {'vip': 0.8})
        for stmt in cls.body:
            if isinstance(stmt, ast.Assign) and isinstance(stmt.value, (ast.List, ast.Dict, ast.Set)):
                is_empty = (
                    isinstance(stmt.value, (ast.List, ast.Set)) and len(stmt.value.elts) == 0
                ) or (isinstance(stmt.value, ast.Dict) and len(stmt.value.keys) == 0)
                target_names = [t.id for t in stmt.targets if isinstance(t, ast.Name)]
                if target_names:
                    attr = target_names[0]
                    if attr in mutated_self_attrs or (is_empty and not attr.isupper()):
                        findings.append(
                            Diagnostic(
                                line=stmt.lineno,
                                code="AST003",
                                message=(
                                    f"Mutable class attribute '{cls.name}.{attr}' "
                                    "is shared across all instances; initialize it in __init__"
                                ),
                                source="ast",
                                severity="warning",
                            )
                        )

        methods = {
            stmt.name: stmt for stmt in cls.body if isinstance(stmt, ast.FunctionDef)
        }

        # SOLID-SRP: class method mixing computation (return value) with print() I/O
        for method in methods.values():
            has_print = any(
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id == "print"
                for sub in ast.walk(method)
            )
            has_return_val = any(
                isinstance(sub, ast.Return) and sub.value is not None
                for sub in ast.walk(method)
            )
            if has_print and has_return_val:
                findings.append(
                    Diagnostic(
                        line=method.lineno,
                        code="SOLID-SRP",
                        message=(
                            f"Single Responsibility smell: {cls.name}.{method.name} "
                            "mixes calculation with print() I/O"
                        ),
                        source="ast",
                        severity="info",
                    )
                )

        # SOLID-DIP: __init__ directly instantiating another class defined in the file
        init_fn = methods.get("__init__")
        if init_fn is not None:
            init_params = {a.arg for a in init_fn.args.args[1:]}
            for sub in ast.walk(init_fn):
                if (
                    isinstance(sub, ast.Assign)
                    and isinstance(sub.value, ast.Call)
                    and isinstance(sub.value.func, ast.Name)
                    and sub.value.func.id in defined_classes
                    and sub.value.func.id != cls.name
                    and not init_params
                ):
                    dep = sub.value.func.id
                    findings.append(
                        Diagnostic(
                            line=sub.lineno,
                            code="SOLID-DIP",
                            message=(
                                f"Dependency Inversion smell: {cls.name}.__init__ hardcodes "
                                f"{dep}() instead of accepting an injected dependency"
                            ),
                            source="ast",
                            severity="info",
                        )
                    )

        # SOLID-LSP: subclass setter mutating more attributes than parent setter
        for base in cls.bases:
            if isinstance(base, ast.Name) and base.id in defined_classes:
                parent = defined_classes[base.id]
                parent_methods = {
                    s.name: s for s in parent.body if isinstance(s, ast.FunctionDef)
                }
                for name, method in methods.items():
                    if name.startswith("set_") and name in parent_methods:
                        parent_attrs = _self_assigned_attrs(parent_methods[name])
                        child_attrs = _self_assigned_attrs(method)
                        if len(child_attrs) > len(parent_attrs) and parent_attrs:
                            findings.append(
                                Diagnostic(
                                    line=method.lineno,
                                    code="SOLID-LSP",
                                    message=(
                                        f"Liskov Substitution violation: {cls.name}.{name} mutates "
                                        f"{sorted(child_attrs)}, breaking {parent.name}.{name}'s contract"
                                    ),
                                    source="ast",
                                    severity="warning",
                                )
                            )
                            break

    # Deduplicate by (line, code)
    seen: set[tuple[int, str]] = set()
    unique: list[Diagnostic] = []
    for item in findings:
        key = (item.line, item.code)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def analyze(code: str) -> list[Diagnostic]:
    """Run every available analyzer and return normalized diagnostics."""
    err = syntax_error(code)
    if err is not None:
        return [err]
    result = run_ruff(code)
    result.extend(_ast_checks(code))
    return result
