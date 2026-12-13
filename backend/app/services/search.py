"""Hybrid retrieval: vector similarity fused with lexical chunk search.

Semantic results come from Chroma, keyword results from PostgreSQL. Results are
merged with reciprocal rank fusion, then re-loaded from the database so renamed
documents, deleted rows and non-indexed documents never leak through the index.
"""

from __future__ import annotations

import logging
import math
import re
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.embeddings import EmbeddingError, embed_query
from app.services.vector_store import VectorMatch, VectorStoreError, get_vector_store

logger = logging.getLogger("app.search")

MAX_PAGE_SIZE = 50
MAX_QUERY_LENGTH = 500
MAX_CANDIDATES = 100
RRF_K = 60
SNIPPET_CHARS = 320

_TERM_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "with",
    }
)


class MatchType(str, Enum):
    SEMANTIC = "semantic"
    KEYWORD = "keyword"
    HYBRID = "hybrid"


@dataclass(frozen=True, slots=True)
class SearchHit:
    """A citation-ready chunk with the document's current display name."""

    document_id: uuid.UUID
    filename: str
    page_number: int
    chunk_index: int
    text: str
    snippet: str
    score: float
    match_type: MatchType


@dataclass(frozen=True, slots=True)
class SearchPage:
    items: list[SearchHit]
    total: int
    page: int
    page_size: int
    pages: int
    has_next: bool


@dataclass(slots=True)
class _FusedHit:
    rrf: float = 0.0
    semantic: float | None = None
    keyword: float | None = None


def _keyword_terms(query: str) -> list[str]:
    tokens = _TERM_RE.findall(query.lower())
    meaningful = [token for token in tokens if token not in _STOPWORDS]
    selected = meaningful or tokens
    return list(dict.fromkeys(selected))[:8]


def _keyword_score(text: str, terms: Sequence[str]) -> float:
    lower = text.lower()
    matched = sum(1 for term in terms if term in lower)
    occurrences = sum(lower.count(term) for term in terms)
    return matched * 2.0 + math.log1p(occurrences)


def _snippet(text: str, terms: Sequence[str]) -> str:
    lower = text.lower()
    positions = [position for term in terms if (position := lower.find(term)) >= 0]
    start = max(0, min(positions) - 100) if positions else 0
    end = min(len(text), start + SNIPPET_CHARS)
    fragment = " ".join(text[start:end].split())
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(text) else ""
    return f"{prefix}{fragment}{suffix}"


async def _keyword_candidates(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    terms: Sequence[str],
    document_ids: Sequence[uuid.UUID] | None,
    limit: int,
) -> list[tuple[DocumentChunk, Document, float]]:
    if not terms:
        return []
    if document_ids is not None and not document_ids:
        return []

    conditions = [
        Document.owner_id == owner_id,
        Document.status == DocumentStatus.INDEXED,
        or_(*[DocumentChunk.content.icontains(term, autoescape=True) for term in terms]),
    ]
    if document_ids is not None:
        conditions.append(Document.id.in_(document_ids))

    statement = (
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(*conditions)
        .order_by(DocumentChunk.created_at.desc(), DocumentChunk.id)
        .limit(limit)
    )
    rows = (await db.execute(statement)).all()

    scored = [(chunk, document, _keyword_score(chunk.content, terms)) for chunk, document in rows]
    best = max((score for _, _, score in scored), default=0.0)
    if best > 0.0:
        scored = [(chunk, document, score / best) for chunk, document, score in scored]
    scored.sort(key=lambda item: (-item[2], str(item[0].id)))
    return scored[:limit]


async def _load_semantic_rows(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    matches: Sequence[VectorMatch],
) -> dict[tuple[uuid.UUID, int], tuple[DocumentChunk, Document]]:
    if not matches:
        return {}

    clauses = [
        and_(
            DocumentChunk.document_id == match.document_id,
            DocumentChunk.chunk_index == match.chunk_index,
        )
        for match in matches
    ]
    statement = (
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            Document.owner_id == owner_id,
            Document.status == DocumentStatus.INDEXED,
            or_(*clauses),
        )
    )
    rows = (await db.execute(statement)).all()
    return {(chunk.document_id, chunk.chunk_index): (chunk, document) for chunk, document in rows}


def _merge_results(
    *,
    semantic: Sequence[VectorMatch],
    keyword: Sequence[tuple[DocumentChunk, Document, float]],
    semantic_rows: dict[tuple[uuid.UUID, int], tuple[DocumentChunk, Document]],
    terms: Sequence[str],
) -> list[SearchHit]:
    rows: dict[tuple[uuid.UUID, int], tuple[DocumentChunk, Document]] = dict(semantic_rows)
    for chunk, document, _ in keyword:
        rows[(chunk.document_id, chunk.chunk_index)] = (chunk, document)

    entries: dict[tuple[uuid.UUID, int], _FusedHit] = {}

    for rank, match in enumerate(semantic, start=1):
        key = (match.document_id, match.chunk_index)
        if key not in rows:
            continue
        entry = entries.setdefault(key, _FusedHit())
        entry.rrf += 1.0 / (RRF_K + rank)
        entry.semantic = match.score

    for rank, (chunk, _, score) in enumerate(keyword, start=1):
        key = (chunk.document_id, chunk.chunk_index)
        entry = entries.setdefault(key, _FusedHit())
        entry.rrf += 1.0 / (RRF_K + rank)
        entry.keyword = score

    if not entries:
        return []
    best_rrf = max(entry.rrf for entry in entries.values())
    if best_rrf <= 0.0:
        return []

    hits: list[SearchHit] = []
    for key, entry in entries.items():
        pair = rows.get(key)
        if pair is None:
            continue
        chunk, document = pair
        if entry.semantic is not None and entry.keyword is not None:
            match_type = MatchType.HYBRID
        elif entry.semantic is not None:
            match_type = MatchType.SEMANTIC
        else:
            match_type = MatchType.KEYWORD
        hits.append(
            SearchHit(
                document_id=document.id,
                filename=document.filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                text=chunk.content,
                snippet=_snippet(chunk.content, terms),
                score=round(entry.rrf / best_rrf, 4),
                match_type=match_type,
            )
        )

    hits.sort(
        key=lambda hit: (
            -hit.score,
            hit.filename.lower(),
            hit.page_number,
            hit.chunk_index,
        )
    )
    return hits


async def search_documents(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    query: str,
    document_ids: Sequence[uuid.UUID] | None = None,
    page: int = 1,
    page_size: int = 10,
) -> SearchPage:
    """Search the caller's indexed chunks using semantic and keyword signals."""
    cleaned = query.strip()
    if not cleaned:
        raise BadRequestError("Search query must not be empty.")
    if len(cleaned) > MAX_QUERY_LENGTH:
        raise BadRequestError(f"Search query must be at most {MAX_QUERY_LENGTH} characters.")

    page = max(1, page)
    page_size = min(max(1, page_size), MAX_PAGE_SIZE)
    settings = get_settings()
    candidate_limit = min(
        MAX_CANDIDATES,
        max(20, settings.retrieval_top_k, page * page_size * 3),
    )
    terms = _keyword_terms(cleaned)

    semantic: list[VectorMatch] = []
    try:
        query_vector = await embed_query(cleaned)
        semantic = await get_vector_store().query(
            owner_id=owner_id,
            embedding=query_vector,
            top_k=candidate_limit,
            min_score=settings.retrieval_min_score,
            document_ids=document_ids,
        )
    except (EmbeddingError, VectorStoreError):
        # Keyword search remains useful during a provider or index outage.
        logger.warning(
            "Semantic search unavailable; falling back to keyword search", exc_info=False
        )

    keyword = await _keyword_candidates(
        db,
        owner_id=owner_id,
        terms=terms,
        document_ids=document_ids,
        limit=candidate_limit,
    )
    semantic_rows = await _load_semantic_rows(db, owner_id=owner_id, matches=semantic)
    hits = _merge_results(
        semantic=semantic,
        keyword=keyword,
        semantic_rows=semantic_rows,
        terms=terms,
    )

    total = len(hits)
    pages = math.ceil(total / page_size) if total else 0
    offset = (page - 1) * page_size
    return SearchPage(
        items=hits[offset : offset + page_size],
        total=total,
        page=page,
        page_size=page_size,
        pages=pages,
        has_next=page * page_size < total,
    )
