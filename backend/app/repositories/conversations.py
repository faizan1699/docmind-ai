"""Ownership-scoped conversation and message queries."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.conversation import Conversation
from app.models.message import Message


class ConversationRepository:
    """SQL queries for conversations, always scoped by owner."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def add(self, conversation: Conversation) -> None:
        self._db.add(conversation)

    async def get_owned(
        self,
        conversation_id: uuid.UUID,
        owner_id: uuid.UUID,
        *,
        with_messages: bool = False,
        with_documents: bool = False,
    ) -> Conversation | None:
        statement = select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.owner_id == owner_id,
        )
        options = []
        if with_messages:
            options.append(selectinload(Conversation.messages))
        if with_documents:
            options.append(selectinload(Conversation.documents))
        if options:
            statement = statement.options(*options)
        return await self._db.scalar(statement)

    async def list_owned(
        self,
        owner_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
    ) -> tuple[list[Conversation], int]:
        conditions = [Conversation.owner_id == owner_id]
        total = await self._db.scalar(
            select(func.count()).select_from(Conversation).where(*conditions)
        )
        statement = (
            select(Conversation)
            .where(*conditions)
            .options(selectinload(Conversation.documents))
            .order_by(
                func.coalesce(Conversation.last_message_at, Conversation.created_at).desc(),
                Conversation.id.desc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._db.scalars(statement)).all())
        return items, int(total or 0)

    async def delete_messages(self, conversation_id: uuid.UUID) -> None:
        await self._db.execute(delete(Message).where(Message.conversation_id == conversation_id))
