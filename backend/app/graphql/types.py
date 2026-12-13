"""GraphQL object types for documents."""

from __future__ import annotations

import enum
from datetime import datetime

import strawberry

from app.models.document import Document, DocumentStatus
from app.services.search import MatchType
from app.services.search import SearchHit as ServiceSearchHit


@strawberry.enum(name="DocumentStatus")
class DocumentStatusType(enum.Enum):
    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"

    @classmethod
    def from_model(cls, status: DocumentStatus) -> DocumentStatusType:
        return cls(status.value)


@strawberry.type
class DocumentType:
    id: strawberry.ID
    filename: str
    original_filename: str
    mime_type: str
    file_size: int
    page_count: int | None
    status: DocumentStatusType
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    indexed_at: datetime | None

    @classmethod
    def from_model(cls, document: Document) -> DocumentType:
        return cls(
            id=strawberry.ID(str(document.id)),
            filename=document.filename,
            original_filename=document.original_filename,
            mime_type=document.mime_type,
            file_size=document.file_size,
            page_count=document.page_count,
            status=DocumentStatusType.from_model(document.status),
            error_message=document.error_message,
            created_at=document.created_at,
            updated_at=document.updated_at,
            indexed_at=document.indexed_at,
        )


@strawberry.type
class DocumentConnection:
    items: list[DocumentType]
    total: int
    page: int
    page_size: int
    pages: int
    has_next: bool


@strawberry.enum(name="SearchMatchType")
class SearchMatchTypeType(enum.Enum):
    SEMANTIC = MatchType.SEMANTIC.value
    KEYWORD = MatchType.KEYWORD.value
    HYBRID = MatchType.HYBRID.value

    @classmethod
    def from_model(cls, value: MatchType) -> SearchMatchTypeType:
        return cls(value.value)


@strawberry.type
class SearchHitType:
    document_id: strawberry.ID
    filename: str
    page_number: int
    chunk_index: int
    snippet: str
    score: float
    match_type: SearchMatchTypeType

    @classmethod
    def from_hit(cls, hit: ServiceSearchHit) -> SearchHitType:
        return cls(
            document_id=strawberry.ID(str(hit.document_id)),
            filename=hit.filename,
            page_number=hit.page_number,
            chunk_index=hit.chunk_index,
            snippet=hit.snippet,
            score=hit.score,
            match_type=SearchMatchTypeType.from_model(hit.match_type),
        )


@strawberry.type
class SearchConnection:
    items: list[SearchHitType]
    total: int
    page: int
    page_size: int
    pages: int
    has_next: bool
