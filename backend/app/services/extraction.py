"""PDF text extraction and page-aware chunking.

Extraction is synchronous (PyMuPDF is CPU-bound), so callers run it in a
thread pool. Chunks never span pages, which keeps citations exact.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pymupdf


class IngestionError(Exception):
    """A deterministic ingestion failure worth surfacing to the user."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(slots=True)
class ChunkSpec:
    index: int
    page_number: int
    content: str
    token_count: int


def extract_pages(path: str | Path, *, max_pages: int) -> list[str]:
    """Return the plain text of every page, preserving page numbers."""
    source = Path(path)
    if not source.exists():
        raise IngestionError("The stored PDF is missing.", code="file_missing")

    try:
        document = pymupdf.open(source)
    except Exception as exc:  # PyMuPDF raises several low-level error types
        raise IngestionError("The PDF could not be opened.", code="invalid_pdf") from exc

    try:
        if document.needs_pass:
            raise IngestionError(
                "This PDF is password-protected and cannot be processed.",
                code="password_protected",
            )
        if document.page_count == 0:
            raise IngestionError("The PDF has no pages.", code="empty_pdf")
        if document.page_count > max_pages:
            raise IngestionError(
                f"The PDF has {document.page_count} pages; the limit is {max_pages}.",
                code="too_many_pages",
            )
        return [
            document.load_page(index).get_text("text") or "" for index in range(document.page_count)
        ]
    finally:
        document.close()


def chunk_pages(
    pages: list[str],
    *,
    chunk_size: int,
    chunk_overlap: int,
) -> list[ChunkSpec]:
    """Split page text into overlapping windows with a global chunk index."""
    step = max(1, chunk_size - chunk_overlap)
    chunks: list[ChunkSpec] = []

    for page_index, raw_text in enumerate(pages, start=1):
        text = raw_text.replace("\r\n", "\n").strip()
        if not text:
            continue
        start = 0
        while start < len(text):
            piece = text[start : start + chunk_size].strip()
            if piece:
                chunks.append(
                    ChunkSpec(
                        index=len(chunks),
                        page_number=page_index,
                        content=piece,
                        # Cheap approximation; the embedding model's tokenizer
                        # is authoritative in Phase 4.
                        token_count=max(1, len(piece) // 4),
                    )
                )
            if start + chunk_size >= len(text):
                break
            start += step

    return chunks
