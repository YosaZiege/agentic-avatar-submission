"""RAG over the Python/pytest documentation corpus.

ChromaDB and the embedding model are optional dependencies: the module degrades
to an empty retriever when they are not installed, so the app still runs.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..schemas.events import Citation

log = logging.getLogger(__name__)

EMBEDDING_MODEL = "chromadb-default-onnx (all-MiniLM-L6-v2)"


class KnowledgeBase:
    def __init__(self, persist_dir: Path, collection: str) -> None:
        self.persist_dir = persist_dir
        self.collection_name = collection
        self._collection: Any | None = None

    def _get_collection(self) -> Any | None:
        if self._collection is not None:
            return self._collection
        try:
            import chromadb
        except ImportError:
            log.warning("chromadb not installed; RAG disabled (uv sync --extra rag)")
            return None
        client = chromadb.PersistentClient(path=str(self.persist_dir))
        # Default embedding function: local ONNX MiniLM, no torch/CUDA required.
        self._collection = client.get_or_create_collection(name=self.collection_name)
        return self._collection

    def query(self, text: str, k: int = 5) -> list[Citation]:
        collection = self._get_collection()
        if collection is None or collection.count() == 0:
            return []
        n = min(k, collection.count())
        result = collection.query(query_texts=[text], n_results=n)
        documents = (result.get("documents") or [[]])[0]
        citations: list[Citation] = []
        for idx, (doc_id, meta, distance) in enumerate(
            zip(result["ids"][0], result["metadatas"][0], result["distances"][0])
        ):
            raw_text = documents[idx] if idx < len(documents) and documents[idx] else ""
            excerpt = " ".join(raw_text.split())[:260].strip() or None
            citations.append(
                Citation(
                    doc=(meta or {}).get("doc", "python-docs"),
                    section=(meta or {}).get("section") or None,
                    chunk_id=doc_id,
                    score=float(distance),
                    excerpt=excerpt,
                )
            )
        return citations

    def reset(self) -> None:
        """Drop the collection (used when rebuilding the knowledge base)."""
        try:
            import chromadb
            from chromadb.errors import NotFoundError
        except ImportError as exc:
            raise RuntimeError("chromadb is not installed; run: uv sync --extra rag") from exc
        client = chromadb.PersistentClient(path=str(self.persist_dir))
        try:
            client.delete_collection(self.collection_name)
        except (NotFoundError, ValueError):
            pass
        self._collection = None

    def existing_ids(self) -> set[str]:
        collection = self._get_collection()
        if collection is None or collection.count() == 0:
            return set()
        return set(collection.get(include=[])["ids"])

    def ingest(
        self,
        chunks: list[dict[str, Any]],
        batch_size: int = 500,
        on_progress: Callable[[int], None] | None = None,
    ) -> int:
        """Chunks: {id, text, doc, section}. Returns the number ingested."""
        collection = self._get_collection()
        if collection is None:
            raise RuntimeError("chromadb is not installed; run: uv sync --extra rag")
        total = 0
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            collection.upsert(
                ids=[c["id"] for c in batch],
                documents=[c["text"] for c in batch],
                metadatas=[
                    {"doc": c["doc"], "section": c.get("section", "")} for c in batch
                ],
            )
            total += len(batch)
            if on_progress is not None:
                on_progress(total)
        return total
