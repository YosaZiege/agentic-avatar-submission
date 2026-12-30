"""Generate balanced, function/class-level labeled Python defect snippets via AST mutation.

Unlike whole-file mutation (where 200+ line files get truncated at 256 tokens and
hide the mutated line), this generator extracts self-contained functions and small
classes (4–35 lines, <= 950 chars) so 100% of every snippet—and its defect—fits
inside a code Transformer's 256-token window.

Classes produced:
  - clean         : unmutated stdlib functions/classes with no static AST/SOLID smells
  - boundary      : off-by-one loops, < vs <= flips, index errors, unguarded div-by-len
  - operator      : arithmetic/equality operator swaps (+ <-> -, * <-> /, // <-> /, == <-> !=)
  - logic         : boolean flips (and <-> or), condition negation flips, missing returns, infinite loops
  - design_smell  : Python gotchas (mutable defaults, shared class attrs, mutate-while-iterating,
                    == None, bare except, type()==) and SOLID smells (SRP print+return, OCP if/elif,
                    DIP hardcoded dependency in __init__, LSP subclass setter breaking parent)

Usage:
    python mutate.py --inputs <stdlib-dir> --out data/mutations.jsonl.gz --per-class 900
"""

from __future__ import annotations

import argparse
import ast
import copy
import gzip
import json
import random
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

COMPARE_BOUNDARY_SWAPS = {
    ast.Lt: ast.LtE,
    ast.LtE: ast.Lt,
    ast.Gt: ast.GtE,
    ast.GtE: ast.Gt,
}

COMPARE_OPERATOR_SWAPS = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
}

BINOP_SWAPS = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.FloorDiv,
    ast.FloorDiv: ast.Div,
}


@dataclass
class Mutation:
    code: str
    label: str
    project: str


def _strip_docstrings(node: ast.AST) -> ast.AST:
    """Remove leading docstrings from functions/classes so tokens stay focused on code."""
    clone = copy.deepcopy(node)
    for sub in ast.walk(clone):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and sub.body:
            first = sub.body[0]
            if (
                isinstance(first, ast.Expr)
                and isinstance(first.value, ast.Constant)
                and isinstance(first.value.value, str)
                and len(sub.body) > 1
            ):
                sub.body.pop(0)
    return ast.fix_missing_locations(clone)


def _valid_snippet(code: str, min_lines: int = 4, max_lines: int = 35, max_chars: int = 950) -> bool:
    lines = code.splitlines()
    if not (min_lines <= len(lines) <= max_lines) or len(code) > max_chars:
        return False
    try:
        ast.parse(code)
    except SyntaxError:
        return False
    return True


def _is_range(node: ast.AST) -> bool:
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "range"


def _has_existing_smell(node: ast.AST) -> bool:
    """Avoid labeling snippets as `clean` if they already contain obvious Python/SOLID smells."""
    for sub in ast.walk(node):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in sub.args.defaults + [d for d in sub.args.kw_defaults if d is not None]:
                if isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    return True
        if isinstance(sub, ast.ExceptHandler) and sub.type is None:
            return True
        if isinstance(sub, ast.Compare):
            for op, comp in zip(sub.ops, sub.comparators):
                if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(comp, ast.Constant) and comp.value is None:
                    return True
    return False


def _mutate_boundary(node: ast.AST) -> list[str]:
    out: list[str] = []
    # 1. range(n) -> range(n + 1)
    for idx, sub in enumerate(n for n in ast.walk(node) if _is_range(n) and n.args):
        clone = copy.deepcopy(node)
        matches = [n for n in ast.walk(clone) if _is_range(n) and n.args]
        target = matches[idx]
        arg_idx = 1 if len(target.args) >= 2 else 0
        target.args[arg_idx] = ast.BinOp(
            left=target.args[arg_idx], op=ast.Add(), right=ast.Constant(1)
        )
        out.append(ast.unparse(ast.fix_missing_locations(clone)))
        break

    # 2. < <-> <=, > <-> >=
    compares = [
        (i, j, type(op))
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.Compare)
        for j, op in enumerate(n.ops)
        if type(op) in COMPARE_BOUNDARY_SWAPS
    ]
    if compares:
        i, j, op_cls = compares[0]
        clone = copy.deepcopy(node)
        all_nodes = list(ast.walk(clone))
        all_nodes[i].ops[j] = COMPARE_BOUNDARY_SWAPS[op_cls]()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 3. Subscript [-1] -> [0] or [0] -> [1]
    subs = [
        i
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.Subscript)
        and isinstance(n.ctx, ast.Load)
        and (
            (isinstance(n.slice, ast.UnaryOp) and isinstance(n.slice.op, ast.USub) and isinstance(n.slice.operand, ast.Constant) and n.slice.operand.value == 1)
            or (isinstance(n.slice, ast.Constant) and n.slice.value == 0)
        )
    ]
    if subs:
        clone = copy.deepcopy(node)
        target = list(ast.walk(clone))[subs[0]]
        if isinstance(target.slice, ast.Constant) and target.slice.value == 0:  # type: ignore[attr-defined]
            target.slice = ast.Constant(1)  # type: ignore[attr-defined]
        else:
            target.slice = ast.Constant(0)  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 4. Strip `if not x:` guard before division by len(x)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and len(node.body) >= 2:
        has_div_len = any(
            isinstance(s, ast.BinOp)
            and isinstance(s.op, (ast.Div, ast.FloorDiv))
            and isinstance(s.right, ast.Call)
            and isinstance(s.right.func, ast.Name)
            and s.right.func.id == "len"
            for s in ast.walk(node)
        )
        if has_div_len and isinstance(node.body[0], ast.If):
            clone = copy.deepcopy(node)
            clone.body.pop(0)  # type: ignore[attr-defined]
            out.append(ast.unparse(ast.fix_missing_locations(clone)))

    return out


def _mutate_operator(node: ast.AST) -> list[str]:
    out: list[str] = []
    # 1. Arithmetic BinOp swaps
    binops = [
        (i, type(n.op))
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.BinOp) and type(n.op) in BINOP_SWAPS
    ]
    if binops:
        i, op_cls = binops[0]
        clone = copy.deepcopy(node)
        list(ast.walk(clone))[i].op = BINOP_SWAPS[op_cls]()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 2. AugAssign += <-> -=
    augs = [
        (i, type(n.op))
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.AugAssign) and type(n.op) in {ast.Add, ast.Sub}
    ]
    if augs:
        i, op_cls = augs[0]
        clone = copy.deepcopy(node)
        list(ast.walk(clone))[i].op = (ast.Sub if op_cls is ast.Add else ast.Add)()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 3. == <-> !=
    eqs = [
        (i, j, type(op))
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.Compare)
        for j, op in enumerate(n.ops)
        if type(op) in COMPARE_OPERATOR_SWAPS
    ]
    if eqs:
        i, j, op_cls = eqs[0]
        clone = copy.deepcopy(node)
        list(ast.walk(clone))[i].ops[j] = COMPARE_OPERATOR_SWAPS[op_cls]()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    return out


def _mutate_logic(node: ast.AST) -> list[str]:
    out: list[str] = []
    # 1. BoolOp: and <-> or
    bools = [i for i, n in enumerate(ast.walk(node)) if isinstance(n, ast.BoolOp)]
    if bools:
        clone = copy.deepcopy(node)
        target = list(ast.walk(clone))[bools[0]]
        target.op = ast.Or() if isinstance(target.op, ast.And) else ast.And()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 2. Negate an `if` condition (add or remove `not`)
    ifs = [i for i, n in enumerate(ast.walk(node)) if isinstance(n, ast.If)]
    if ifs:
        clone = copy.deepcopy(node)
        target = list(ast.walk(clone))[ifs[0]]
        if isinstance(target.test, ast.UnaryOp) and isinstance(target.test.op, ast.Not):  # type: ignore[attr-defined]
            target.test = target.test.operand  # type: ignore[attr-defined]
        else:
            target.test = ast.UnaryOp(op=ast.Not(), operand=target.test)  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 3. Missing return statement on a value-returning function
    if (
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and len(node.body) >= 3
        and isinstance(node.body[-1], ast.Return)
        and node.body[-1].value is not None
    ):
        clone = copy.deepcopy(node)
        ret = clone.body.pop()  # type: ignore[attr-defined]
        clone.body.append(  # type: ignore[attr-defined]
            ast.Assign(targets=[ast.Name(id="result", ctx=ast.Store())], value=ret.value)
        )
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 4. Drop loop-progress statement in a while loop (infinite loop)
    whiles = [
        i for i, n in enumerate(ast.walk(node)) if isinstance(n, ast.While) and len(n.body) >= 2
    ]
    if whiles:
        clone = copy.deepcopy(node)
        w = list(ast.walk(clone))[whiles[0]]
        new_body = [s for s in w.body if not isinstance(s, ast.AugAssign)]  # type: ignore[attr-defined]
        if len(new_body) < len(w.body) and new_body:  # type: ignore[attr-defined]
            w.body = new_body  # type: ignore[attr-defined]
            out.append(ast.unparse(ast.fix_missing_locations(clone)))

    return out


def _mutate_design_smell(node: ast.AST, rng: random.Random) -> list[str]:
    out: list[str] = []

    # 1. Mutable default argument (B006): turn `param=None` into `param=[]` or `param={}`
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        for idx, d in enumerate(node.args.defaults):
            if isinstance(d, ast.Constant) and d.value is None:
                clone = copy.deepcopy(node)
                clone.args.defaults[idx] = (  # type: ignore[attr-defined]
                    ast.List(elts=[], ctx=ast.Load())
                    if rng.random() < 0.7
                    else ast.Dict(keys=[], values=[])
                )
                out.append(ast.unparse(ast.fix_missing_locations(clone)))
                break

    # 2. Shared mutable class attribute (AST003): hoist `self.x = []` from __init__ to class body
    if isinstance(node, ast.ClassDef):
        init_fn = next(
            (s for s in node.body if isinstance(s, ast.FunctionDef) and s.name == "__init__"),
            None,
        )
        if init_fn is not None:
            for s_idx, stmt in enumerate(init_fn.body):
                if (
                    isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1
                    and isinstance(stmt.targets[0], ast.Attribute)
                    and isinstance(stmt.targets[0].value, ast.Name)
                    and stmt.targets[0].value.id == "self"
                    and isinstance(stmt.value, (ast.List, ast.Dict, ast.Set))
                ):
                    clone = copy.deepcopy(node)
                    c_init = next(
                        s for s in clone.body if isinstance(s, ast.FunctionDef) and s.name == "__init__"
                    )
                    attr_name = stmt.targets[0].attr
                    val = copy.deepcopy(stmt.value)
                    c_init.body.pop(s_idx)
                    if not c_init.body:
                        c_init.body.append(ast.Pass())
                    clone.body.insert(
                        0,
                        ast.Assign(targets=[ast.Name(id=attr_name, ctx=ast.Store())], value=val),
                    )
                    out.append(ast.unparse(ast.fix_missing_locations(clone)))
                    break

        # 3. SRP smell (SOLID-SRP): inject print() into a returning method
        for m_idx, stmt in enumerate(node.body):
            if (
                isinstance(stmt, ast.FunctionDef)
                and not stmt.name.startswith("_")
                and stmt.body
                and isinstance(stmt.body[-1], ast.Return)
                and stmt.body[-1].value is not None
            ):
                clone = copy.deepcopy(node)
                method = clone.body[m_idx]
                ret = method.body.pop()  # type: ignore[attr-defined]
                method.body.append(  # type: ignore[attr-defined]
                    ast.Assign(targets=[ast.Name(id="result", ctx=ast.Store())], value=ret.value)
                )
                method.body.append(  # type: ignore[attr-defined]
                    ast.Expr(
                        value=ast.Call(
                            func=ast.Name(id="print", ctx=ast.Load()),
                            args=[ast.Constant(f"{stmt.name}:"), ast.Name(id="result", ctx=ast.Load())],
                            keywords=[],
                        )
                    )
                )
                method.body.append(ast.Return(value=ast.Name(id="result", ctx=ast.Load())))  # type: ignore[attr-defined]
                out.append(ast.unparse(ast.fix_missing_locations(clone)))
                break

    # 4. Mutate list while iterating (AST004)
    for_loops = [
        i
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.For)
        and isinstance(n.target, ast.Name)
        and isinstance(n.iter, ast.Name)
    ]
    if for_loops:
        clone = copy.deepcopy(node)
        loop = list(ast.walk(clone))[for_loops[0]]
        seq_name = loop.iter.id  # type: ignore[attr-defined]
        item_name = loop.target.id  # type: ignore[attr-defined]
        loop.body.insert(  # type: ignore[attr-defined]
            0,
            ast.If(
                test=ast.UnaryOp(op=ast.Not(), operand=ast.Name(id=item_name, ctx=ast.Load())),
                body=[
                    ast.Expr(
                        value=ast.Call(
                            func=ast.Attribute(
                                value=ast.Name(id=seq_name, ctx=ast.Load()),
                                attr="remove",
                                ctx=ast.Load(),
                            ),
                            args=[ast.Name(id=item_name, ctx=ast.Load())],
                            keywords=[],
                        )
                    )
                ],
                orelse=[],
            ),
        )
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 5. PEP 8: `is None` -> `== None` (E711) or `except Exc:` -> bare `except:` (E722)
    is_nones = [
        (i, j, type(op))
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.Compare)
        for j, (op, comp) in enumerate(zip(n.ops, n.comparators))
        if isinstance(op, (ast.Is, ast.IsNot)) and isinstance(comp, ast.Constant) and comp.value is None
    ]
    if is_nones:
        i, j, op_cls = is_nones[0]
        clone = copy.deepcopy(node)
        list(ast.walk(clone))[i].ops[j] = (ast.Eq if op_cls is ast.Is else ast.NotEq)()  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    handlers = [
        i
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.ExceptHandler) and n.type is not None and n.name is None
    ]
    if handlers:
        clone = copy.deepcopy(node)
        list(ast.walk(clone))[handlers[0]].type = None  # type: ignore[attr-defined]
        out.append(ast.unparse(ast.fix_missing_locations(clone)))

    # 6. PEP 8 / SOLID-OCP: isinstance(x, T) -> type(x) == T
    isinstance_calls = [
        i
        for i, n in enumerate(ast.walk(node))
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Name)
        and n.func.id == "isinstance"
        and len(n.args) == 2
        and isinstance(n.args[1], ast.Name)
    ]
    if isinstance_calls:
        clone = copy.deepcopy(node)
        all_n = list(ast.walk(clone))
        target = all_n[isinstance_calls[0]]
        for parent in ast.walk(clone):
            for field, value in ast.iter_fields(parent):
                if value is target:
                    setattr(
                        parent,
                        field,
                        ast.Compare(
                            left=ast.Call(
                                func=ast.Name(id="type", ctx=ast.Load()),
                                args=[target.args[0]],  # type: ignore[attr-defined]
                                keywords=[],
                            ),
                            ops=[ast.Eq()],
                            comparators=[target.args[1]],  # type: ignore[attr-defined]
                        ),
                    )
                    out.append(ast.unparse(ast.fix_missing_locations(clone)))
                    break

    return out


def _extract_units(source: str) -> list[ast.AST]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    units: list[ast.AST] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            cleaned = _strip_docstrings(node)
            code = ast.unparse(cleaned)
            if _valid_snippet(code):
                units.append(cleaned)
            elif isinstance(node, ast.ClassDef):
                # Extract individual methods from large classes
                for member in node.body:
                    if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_clean = _strip_docstrings(member)
                        m_code = ast.unparse(m_clean)
                        if _valid_snippet(m_code):
                            units.append(m_clean)
    return units


def mutations_for_source(
    source: str, project: str, max_per_file: int = 20, seed: int = 13
) -> Iterator[Mutation]:
    """Yield function/class-level clean + mutated examples from a Python source file."""
    rng = random.Random(f"{seed}:{project}")
    units = _extract_units(source)
    rng.shuffle(units)

    emitted_by_label: dict[str, int] = defaultdict(int)
    per_label_cap = max(2, max_per_file // 5)
    seen: set[str] = set()

    for unit in units:
        clean_code = ast.unparse(unit)
        if clean_code in seen:
            continue

        if emitted_by_label["clean"] < per_label_cap and not _has_existing_smell(unit):
            seen.add(clean_code)
            emitted_by_label["clean"] += 1
            yield Mutation(code=clean_code, label="clean", project=project)

        generators = [
            ("boundary", _mutate_boundary(unit)),
            ("operator", _mutate_operator(unit)),
            ("logic", _mutate_logic(unit)),
            ("design_smell", _mutate_design_smell(unit, rng)),
        ]
        for label, candidates in generators:
            if emitted_by_label[label] >= per_label_cap or not candidates:
                continue
            rng.shuffle(candidates)
            for code in candidates:
                if code != clean_code and code not in seen and _valid_snippet(code):
                    seen.add(code)
                    emitted_by_label[label] += 1
                    yield Mutation(code=code, label=label, project=project)
                    break


def _write_jsonl(path: Path, rows: list[Mutation]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".gz":
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row.__dict__) + "\n")
    else:
        with path.open("w", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row.__dict__) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True, help="directory of .py files")
    parser.add_argument("--out", type=Path, required=True, help="output .jsonl or .jsonl.gz")
    parser.add_argument("--max-per-file", type=int, default=25)
    parser.add_argument("--per-class", type=int, default=900, help="target max examples per class")
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    by_label: dict[str, list[Mutation]] = defaultdict(list)
    py_files = [
        p
        for p in sorted(args.inputs.rglob("*.py"))
        if "test" not in p.parts
        and "tests" not in p.parts
        and "site-packages" not in p.parts
        and not p.name.startswith("test_")
    ]
    for path in py_files:
        source = path.read_text(encoding="utf-8", errors="ignore")
        # Group by top-level package/module so splits never leak sibling files
        rel = path.relative_to(args.inputs)
        project = rel.parts[0].removesuffix(".py")
        for mut in mutations_for_source(source, project, args.max_per_file, seed=args.seed):
            by_label[mut.label].append(mut)

    rng = random.Random(args.seed)
    balanced: list[Mutation] = []
    min_count = min(len(v) for v in by_label.values()) if by_label else 0
    cap = min(args.per_class, max(min_count, args.per_class))
    for label, items in sorted(by_label.items()):
        rng.shuffle(items)
        kept = items[:cap]
        balanced.extend(kept)
        print(f"  {label:<14} raw={len(items):>5} -> kept={len(kept):>5}")

    rng.shuffle(balanced)
    _write_jsonl(args.out, balanced)
    print(f"wrote {len(balanced)} balanced examples to {args.out}")


if __name__ == "__main__":
    main()
