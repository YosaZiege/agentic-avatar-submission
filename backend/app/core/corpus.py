"""Documentation corpus chunking (Markdown + reStructuredText).

Kept in the app package (not the script) so it can be unit tested.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

SUFFIXES = {".md", ".rst", ".txt"}
MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
UNDERLINE_CHARS = set("=-~^*\"'`:.+#_")


def _is_underline(line: str) -> bool:
    stripped = line.strip()
    return len(stripped) >= 3 and len(set(stripped)) == 1 and stripped[0] in UNDERLINE_CHARS


def chunk_text(
    lines: list[str], max_words: int = 180, overlap: int = 30
) -> Iterator[tuple[str | None, str]]:
    """Yield (section, chunk) pairs, tracking Markdown and RST headings."""
    section: str | None = None
    buffer: list[str] = []

    def flush() -> tuple[str | None, str] | None:
        nonlocal buffer
        if not buffer:
            return None
        words = " ".join(buffer).split()
        if not words:
            buffer = []
            return None
        chunk = " ".join(words)
        buffer = words[-overlap:] if overlap else []
        return section, chunk

    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        next_stripped = lines[index + 1].strip() if index + 1 < len(lines) else ""

        md_match = MD_HEADING.match(stripped)
        if md_match:
            pending = flush()
            if pending:
                yield pending
            buffer.clear()
            section = md_match.group(2).strip()
            buffer = [section]
            index += 1
            continue

        is_rst_heading = (
            stripped
            and not _is_underline(line)
            and not stripped.startswith("..")
            and _is_underline(next_stripped)
            and len(next_stripped) >= max(3, len(stripped) // 2)
        )
        if is_rst_heading:
            pending = flush()
            if pending:
                yield pending
            buffer.clear()
            section = stripped
            buffer = [section]
            index += 2
            continue

        if _is_underline(line):
            index += 1
            continue

        buffer.append(line)
        if len(" ".join(buffer).split()) >= max_words:
            pending = flush()
            if pending:
                yield pending
        index += 1

    pending = flush()
    if pending:
        yield pending


def iter_chunks(
    docs_dir: Path, max_words: int = 180, overlap: int = 30, min_words: int = 15
) -> Iterator[dict[str, str | None]]:
    """Walk a documentation directory and yield chunk dicts with unique ids."""
    seen: set[str] = set()
    for path in sorted(docs_dir.rglob("*")):
        if path.suffix.lower() not in SUFFIXES:
            continue
        relative = path.relative_to(docs_dir).with_suffix("")
        slug = "-".join(relative.parts)
        text = path.read_text(encoding="utf-8", errors="ignore")
        for index, (section, chunk) in enumerate(
            chunk_text(text.splitlines(), max_words=max_words, overlap=overlap)
        ):
            if len(chunk.split()) < min_words or chunk in seen:
                continue
            seen.add(chunk)
            yield {
                "id": f"{slug}-{index:04d}",
                "text": chunk,
                "doc": path.stem,
                "section": section,
            }
