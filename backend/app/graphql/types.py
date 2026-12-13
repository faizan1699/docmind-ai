"""GraphQL object types for documents."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

import strawberry

from app.models.conversation import Conversation
from app.models.document import Document, DocumentStatus
from app.models.message import Message, MessageRole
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


@strawberry.enum(name="MessageRole")
class MessageRoleType(enum.Enum):
    USER = MessageRole.USER.value
    ASSISTANT = MessageRole.ASSISTANT.value
    SYSTEM = MessageRole.SYSTEM.value

    @classmethod
    def from_model(cls, role: MessageRole) -> MessageRoleType:
        return cls(role.value)


@strawberry.type
class CitationType:
    document_id: strawberry.ID
    filename: str
    page: int
    chunk_index: int
    chunk_id: str
    excerpt: str

    @classmethod
    def from_dict(cls, citation: dict[str, Any]) -> CitationType:
        return cls(
            document_id=strawberry.ID(str(citation.get("document_id", ""))),
            filename=str(citation.get("filename", "")),
            page=int(citation.get("page") or 0),
            chunk_index=int(citation.get("chunk_index") or 0),
            chunk_id=str(citation.get("chunk_id", "")),
            excerpt=str(citation.get("excerpt", "")),
        )


@strawberry.type
class MessageType:
    id: strawberry.ID
    role: MessageRoleType
    content: str
    citations: list[CitationType]
    model_name: str | None
    latency_ms: int | None
    created_at: datetime

    @classmethod
    def from_model(cls, message: Message) -> MessageType:
        return cls(
            id=strawberry.ID(str(message.id)),
            role=MessageRoleType.from_model(message.role),
            content=message.content,
            citations=[CitationType.from_dict(item) for item in message.citations],
            model_name=message.model_name,
            latency_ms=message.latency_ms,
            created_at=message.created_at,
        )


@strawberry.type
class ConversationType:
    id: strawberry.ID
    title: str
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime
    document_ids: list[strawberry.ID]

    @classmethod
    def from_model(cls, conversation: Conversation) -> ConversationType:
        return cls(
            id=strawberry.ID(str(conversation.id)),
            title=conversation.title,
            last_message_at=conversation.last_message_at,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            document_ids=sorted(
                strawberry.ID(str(document.id)) for document in conversation.documents
            ),
        )


@strawberry.type
class ConversationDetailType:
    id: strawberry.ID
    title: str
    last_message_at: datetime | None
    created_at: datetime
    updated_at: datetime
    document_ids: list[strawberry.ID]
    messages: list[MessageType]

    @classmethod
    def from_model(cls, conversation: Conversation) -> ConversationDetailType:
        messages = sorted(
            conversation.messages,
            key=lambda message: (message.created_at, str(message.id)),
        )
        return cls(
            id=strawberry.ID(str(conversation.id)),
            title=conversation.title,
            last_message_at=conversation.last_message_at,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
            document_ids=sorted(
                strawberry.ID(str(document.id)) for document in conversation.documents
            ),
            messages=[MessageType.from_model(message) for message in messages],
        )


@strawberry.type
class ConversationConnection:
    items: list[ConversationType]
    total: int
    page: int
    page_size: int
    pages: int
    has_next: bool
