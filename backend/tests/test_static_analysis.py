import shutil

import pytest

from app.tools.static_analysis import analyze, function_spans, run_ruff, syntax_error

BAD_SYNTAX = "def broken(:\n    pass\n"
UNUSED_IMPORT = "import os\n\n\ndef f():\n    return 1\n"


def test_syntax_error_detected():
    err = syntax_error(BAD_SYNTAX)
    assert err is not None
    assert err.source == "ast"
    assert err.severity == "error"


def test_function_spans():
    code = "def a():\n    pass\n\nclass K:\n    def b(self):\n        pass\n"
    spans = function_spans(code)
    names = {(s.name, s.kind) for s in spans}
    assert ("a", "function") in names
    assert ("K", "class") in names
    assert ("b", "function") in names


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_ruff_flags_unused_import():
    diagnostics = run_ruff(UNUSED_IMPORT)
    assert any("os" in d.message for d in diagnostics)


@pytest.mark.skipif(shutil.which("ruff") is None, reason="ruff not installed")
def test_analyze_returns_syntax_error_only():
    diagnostics = analyze(BAD_SYNTAX)
    assert len(diagnostics) == 1
    assert diagnostics[0].source == "ast"


def test_ast_checks_catch_runtime_and_solid_patterns():
    def codes(src: str) -> set[str]:
        return {d.code for d in analyze(src)}

    assert "AST001" in codes("def spin(n):\n    while n > 0:\n        print(n)\n")
    assert "AST002" in codes("def avg(xs):\n    return sum(xs) / len(xs)\n")
    assert "AST003" in codes("class Cart:\n    items = []\n")
    assert "AST004" in codes("def drop(xs):\n    for x in xs:\n        xs.remove(x)\n")
    assert "AST005" in codes(
        "def tot(xs):\n    s = 0\n    for i in range(len(xs) + 1):\n        s += xs[i]\n    return s\n"
    )
    assert "SOLID-LSP" in codes(
        "class R:\n    def set_w(self, w): self.w = w\n"
        "class S(R):\n    def set_w(self, w): self.w = w; self.h = w\n"
    )
    assert "SOLID-SRP" in codes(
        "class Svc:\n    def calc(self, x):\n        print(x)\n        return x * 2\n"
    )
    assert "SOLID-OCP" in codes(
        "def d(k):\n    if k == 'a': return 1\n    elif k == 'b': return 2\n    elif k == 'c': return 3\n"
    )
    assert "SOLID-DIP" in codes(
        "class Email:\n    pass\nclass Notifier:\n    def __init__(self):\n        self.e = Email()\n"
    )
    assert not codes(
        "class Counter:\n    def __init__(self, start=0):\n        self.value = start\n"
    )
    # Read-only class lookup tables (OCP strategy maps) must NOT trigger AST003
    assert "AST003" not in codes(
        "class DiscountService:\n"
        "    RATES = {'vip': 0.8, 'student': 0.9}\n"
        "    def calculate(self, kind, price):\n"
        "        return price * self.RATES.get(kind, 1.0)\n"
    )
    # Non-empty class dict that IS mutated still triggers AST003
    assert "AST003" in codes(
        "class Cache:\n"
        "    data = {'seed': 1}\n"
        "    def put(self, k, v):\n"
        "        self.data[k] = v\n"
    )
