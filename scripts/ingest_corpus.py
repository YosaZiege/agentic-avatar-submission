"""Chunk a documentation corpus and load it into the RAG knowledge base.

Usage (from the repo root):
    uv run --project backend --extra rag python scripts/ingest_corpus.py --docs corpus
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.core.corpus import iter_chunks  # noqa: E402
from app.core.rag import KnowledgeBase  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docs", type=Path, required=True, help="documentation directory")
    parser.add_argument("--collection", default=None)
    parser.add_argument("--max-chunks", type=int, default=None, help="cap (useful for smoke tests)")
    parser.add_argument("--reset", action="store_true", help="drop the collection before ingesting")
    args = parser.parse_args()

    settings = get_settings()
    collection = args.collection or settings.rag_collection

    chunks = list(iter_chunks(args.docs))
    if not chunks:
        raise SystemExit(f"no documents found under {args.docs}")
    if args.max_chunks:
        chunks = chunks[: args.max_chunks]

    kb = KnowledgeBase(settings.resolved(settings.chroma_dir), collection)
    if args.reset:
        kb.reset()
        print(f"reset collection '{collection}'")
    existing = kb.existing_ids()
    pending = [chunk for chunk in chunks if chunk["id"] not in existing]
    print(
        f"{len(chunks)} chunks found, {len(existing & {c['id'] for c in chunks})} already indexed, "
        f"ingesting {len(pending)} into '{collection}' ..."
    )
    count = kb.ingest(
        pending,
        on_progress=lambda done: print(f"  indexed {done}/{len(pending)}", flush=True),
    )
    print(f"ingested {count} chunks into '{collection}' at {settings.resolved(settings.chroma_dir)}")


if __name__ == "__main__":
    main()
