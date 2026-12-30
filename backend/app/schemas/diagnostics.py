"""Normalized diagnostics shared by every static analysis tool."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class Diagnostic(BaseModel):
    line: int
    col: int = 0
    code: str
    message: str
    source: Literal["ruff", "pylint", "mypy", "bandit", "ast"]
    severity: Literal["error", "warning", "info"] = "warning"


class FunctionSpan(BaseModel):
    name: str
    start: int
    end: int
    kind: Literal["function", "class"] = "function"
