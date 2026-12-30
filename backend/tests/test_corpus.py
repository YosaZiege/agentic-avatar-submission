"""Corpus chunking tests."""

from pathlib import Path

from app.core.corpus import chunk_text, iter_chunks


def test_markdown_headings_become_sections():
    lines = ["# Intro", "", "some words here", "## Details", "more words here"]
    chunks = list(chunk_text(lines, max_words=3, overlap=0))
    sections = [section for section, _ in chunks]
    assert "Intro" in sections
    assert "Details" in sections


def test_rst_underline_headings_become_sections():
    lines = [
        "Coroutines and tasks",
        "********************",
        "",
        "This section outlines high-level asyncio APIs.",
        "",
        "Creating Tasks",
        "--------------",
        "",
        "A task wraps a coroutine.",
    ]
    chunks = list(chunk_text(lines, max_words=5, overlap=0))
    sections = {section for section, _ in chunks}
    assert "Coroutines and tasks" in sections
    assert "Creating Tasks" in sections
    # Heading text stays inside the chunk so retrieval can match it.
    assert any("Creating Tasks" in chunk for _, chunk in chunks)


def test_overlap_keeps_context():
    lines = ["one two three four five six seven eight nine ten"]
    chunks = [chunk for _, chunk in chunk_text(lines, max_words=4, overlap=2)]
    assert len(chunks) > 1
    assert chunks[0].split()[-2:] == chunks[1].split()[:2]


def test_iter_chunks_unique_ids_and_min_words(tmp_path: Path):
    docs = tmp_path / "docs"
    (docs / "a").mkdir(parents=True)
    (docs / "b").mkdir(parents=True)
    body = " ".join(f"word{i}" for i in range(40))
    (docs / "a" / "index.txt").write_text(body)
    (docs / "b" / "index.txt").write_text(body + " extra")
    chunks = list(iter_chunks(docs, max_words=20, overlap=0, min_words=5))
    ids = [c["id"] for c in chunks]
    assert len(ids) == len(set(ids))
    assert all(prefix in ids[0] for prefix in ["a-index"])
