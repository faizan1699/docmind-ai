"""Citation marker validation shared by chat and structured AI tools."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.services.llm import Source

CITATION_EXCERPT_CHARS = 300
_MARKER_RE = re.compile(r"\[S(\d+)\]")


def citations_from_text(text: str, sources: Sequence[Source]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    seen: set[int] = set()
    for match in _MARKER_RE.finditer(text):
        number = int(match.group(1))
        if number in seen or not 1 <= number <= len(sources):
            continue
        seen.add(number)
        source = sources[number - 1]
        citations.append(
            {
                "document_id": str(source.document_id),
                "filename": source.filename,
                "page": source.page_number,
                "chunk_index": source.chunk_index,
                "chunk_id": f"{source.document_id}:{source.chunk_index}",
                "excerpt": source.text[:CITATION_EXCERPT_CHARS],
            }
        )
    return citations


class CitationFilter:
    """Remove invalid source markers from a token stream, even when split."""

    def __init__(self, source_count: int) -> None:
        self._source_count = source_count
        self._buffer = ""

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        output: list[str] = []
        while self._buffer:
            start = self._buffer.find("[")
            if start < 0:
                output.append(self._buffer)
                self._buffer = ""
                break
            if start:
                output.append(self._buffer[:start])
                self._buffer = self._buffer[start:]

            end = self._buffer.find("]")
            if end < 0:
                if len(self._buffer) > 8:
                    output.append(self._buffer[0])
                    self._buffer = self._buffer[1:]
                    continue
                break

            candidate = self._buffer[: end + 1]
            match = _MARKER_RE.fullmatch(candidate)
            if match is not None:
                number = int(match.group(1))
                if 1 <= number <= self._source_count:
                    output.append(candidate)
                self._buffer = self._buffer[end + 1 :]
                continue

            output.append(self._buffer[0])
            self._buffer = self._buffer[1:]
        return "".join(output)

    def flush(self) -> str:
        remaining, self._buffer = self._buffer, ""
        match = _MARKER_RE.fullmatch(remaining)
        if match is None:
            return remaining
        number = int(match.group(1))
        return remaining if 1 <= number <= self._source_count else ""


def sanitize_text(text: str, source_count: int) -> str:
    """Drop invalid markers from a complete string."""
    citation_filter = CitationFilter(source_count)
    return citation_filter.feed(text) + citation_filter.flush()


__all__ = [
    "CITATION_EXCERPT_CHARS",
    "CitationFilter",
    "citations_from_text",
    "sanitize_text",
]
