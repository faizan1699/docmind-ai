"""Conversation lifecycle and message recording."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.conversation import Conversation
from app.models.document import Document, DocumentStatus
from app.models.message import Message, MessageRole
from app.repositories.conversations import ConversationRepository
from app.repositories.documents import DocumentRepository

DEFAULT_TITLE = "New conversation"
MAX_TITLE_LENGTH = 200
MAX_PAGE_SIZE = 50


def _clean_title(title: str | None) -> str:
    cleaned = (title or "").strip()
    if not cleaned:
        return DEFAULT_TITLE
    if len(cleaned) > MAX_TITLE_LENGTH:
        raise BadRequestError(f"Conversation titles must be at most {MAX_TITLE_LENGTH} characters.")
    return cleaned


def _clamp_page(page: int, page_size: int) -> tuple[int, int]:
    return max(1, page), min(max(1, page_size), MAX_PAGE_SIZE)


async def list_conversations(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Conversation], int, int, int, bool]:
    page, page_size = _clamp_page(page, page_size)
    items, total = await ConversationRepository(db).list_owned(
        owner_id,
        page=page,
        page_size=page_size,
    )
    return items, total, page, page_size, page * page_size < total


async def get_conversation(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    conversation_id: uuid.UUID,
    with_messages: bool = True,
) -> Conversation:
    conversation = await ConversationRepository(db).get_owned(
        conversation_id,
        owner_id,
        with_messages=with_messages,
        with_documents=True,
    )
    if conversation is None:
        raise NotFoundError("Conversation not found.")
    return conversation


async def _load_scope_documents(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    document_ids: Sequence[uuid.UUID],
) -> list[Document]:
    repository = DocumentRepository(db)
    documents: list[Document] = []
    seen: set[uuid.UUID] = set()
    for document_id in document_ids:
        if document_id in seen:
            continue
        seen.add(document_id)
        document = await repository.get_owned(document_id, owner_id)
        if document is None:
            raise NotFoundError("Document not found.")
        if document.status is not DocumentStatus.INDEXED:
            raise BadRequestError("Only indexed documents can be added to a conversation.")
        documents.append(document)
    return documents


async def create_conversation(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    title: str | None = None,
    document_ids: Sequence[uuid.UUID] | None = None,
) -> Conversation:
    documents = await _load_scope_documents(
        db,
        owner_id=owner_id,
        document_ids=document_ids or [],
    )
    conversation = Conversation(owner_id=owner_id, title=_clean_title(title))
    conversation.documents = documents
    repository = ConversationRepository(db)
    repository.add(conversation)
    await db.commit()
    return await get_conversation(
        db,
        owner_id=owner_id,
        conversation_id=conversation.id,
        with_messages=False,
    )


async def rename_conversation(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    conversation_id: uuid.UUID,
    title: str,
) -> Conversation:
    conversation = await get_conversation(
        db,
        owner_id=owner_id,
        conversation_id=conversation_id,
        with_messages=False,
    )
    conversation.title = _clean_title(title)
    await db.commit()
    return await get_conversation(
        db,
        owner_id=owner_id,
        conversation_id=conversation_id,
        with_messages=False,
    )


async def delete_conversation(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    conversation_id: uuid.UUID,
) -> None:
    conversation = await get_conversation(
        db,
        owner_id=owner_id,
        conversation_id=conversation_id,
        with_messages=False,
    )
    repository = ConversationRepository(db)
    await repository.delete_messages(conversation_id)
    await db.delete(conversation)
    await db.commit()


async def record_message(
    db: AsyncSession,
    *,
    conversation: Conversation,
    role: MessageRole,
    content: str,
    citations: list[dict[str, object]] | None = None,
    token_usage: dict[str, int] | None = None,
    model_name: str | None = None,
    latency_ms: int | None = None,
) -> Message:
    """Persist one message and keep the conversation's activity timestamp fresh."""
    message = Message(
        conversation_id=conversation.id,
        role=role,
        content=content,
        citations=citations or [],
        token_usage=token_usage or {},
        model_name=model_name,
        latency_ms=latency_ms,
        # Set client-side so messages in one request have a stable, ordered timestamp.
        created_at=datetime.now(UTC),
    )
    db.add(message)
    conversation.last_message_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(message)
    return message


__all__ = [
    "DEFAULT_TITLE",
    "create_conversation",
    "delete_conversation",
    "get_conversation",
    "list_conversations",
    "record_message",
    "rename_conversation",
]
