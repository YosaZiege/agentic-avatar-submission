"""Ordered node registry for the mentor graph."""

from .analyze import analyze_node
from .classify import classify_node
from .explain import explain_node
from .fix import fix_node
from .parse import parse_node
from .retrieve import retrieve_node
from .run_tests import run_after_node, run_before_node
from .testgen import testgen_node
from .verify import verify_node

__all__ = [
    "NODES",
    "analyze_node",
    "classify_node",
    "explain_node",
    "fix_node",
    "parse_node",
    "retrieve_node",
    "run_after_node",
    "run_before_node",
    "testgen_node",
    "verify_node",
]

NODES = [
    parse_node,
    analyze_node,
    classify_node,
    retrieve_node,
    explain_node,
    fix_node,
    testgen_node,
    run_before_node,
    run_after_node,
    verify_node,
]
