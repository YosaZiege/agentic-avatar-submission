"""RAG acceptance check: 5 queries with expected source documents.

Usage:
    uv run --project backend --extra rag python scripts/eval_rag.py
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.core.rag import KnowledgeBase  # noqa: E402

QUERIES: list[tuple[str, set[str]]] = [
    # Realistic query: the ruff message the graph feeds into retrieval.
    ("Do not use mutable data structures for argument defaults", {"programming", "classes"}),
    ("pytest assert introspection failure message", {"assert", "how-to"}),
    ("asyncio create task cancellation", {"asyncio-task"}),
    ("dictionary get method default value", {"stdtypes", "datastructures", "collections"}),
    ("generator yield expression", {"glossary", "expressions", "functional"}),
    # PEP 8 & SOLID mentor queries
    ("Single Responsibility smell mixes calculation with print I/O", {"solid", "classes"}),
    ("Open/Closed smell if/elif dispatch strategy mapping", {"solid"}),
    ("Comparison to None should use is None not ==", {"pep8", "programming"}),
]


def main() -> None:
    settings = get_settings()
    kb = KnowledgeBase(settings.resolved(settings.chroma_dir), settings.rag_collection)
    hits = 0
    for query, expected in QUERIES:
        citations = kb.query(query, k=5)
        docs = [c.doc for c in citations]
        ok = bool(expected & set(docs))
        hits += ok
        print(f"[{'OK' if ok else 'MISS'}] {query!r} -> {docs}")
        for citation in citations[:2]:
            print(f"      {citation.chunk_id} ({citation.doc} / {citation.section})")
    print(f"\n{hits}/{len(QUERIES)} queries hit an expected source document")
    raise SystemExit(0 if hits == len(QUERIES) else 1)


if __name__ == "__main__":
    main()
