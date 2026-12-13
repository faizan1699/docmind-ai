"""Ownership-scoped document queries."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentChunk, DocumentStatus


class DocumentRepository:
    """SQL queries for documents, always scoped by owner."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def add(self, document: Document) -> None:
        self._db.add(document)

    async def get_owned(self, document_id: uuid.UUID, owner_id: uuid.UUID) -> Document | None:
        """Return the document only when it belongs to ``owner_id``."""
        return await self._db.scalar(
            select(Document).where(
                Document.id == document_id,
                Document.owner_id == owner_id,
            )
        )

    async def list_owned(
        self,
        owner_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
        status: DocumentStatus | None = None,
    ) -> tuple[list[Document], int]:
        """Return one page of documents plus the unpaginated total."""
        conditions = [Document.owner_id == owner_id]
        if status is not None:
            conditions.append(Document.status == status)
        if search:
            conditions.append(
                or_(
                    Document.filename.icontains(search, autoescape=True),
                    Document.original_filename.icontains(search, autoescape=True),
                )
            )

        total = await self._db.scalar(select(func.count()).select_from(Document).where(*conditions))
        statement = (
            select(Document)
            .where(*conditions)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._db.scalars(statement)).all())
        return items, int(total or 0)

    async def list_page_chunks(
        self,
        document_id: uuid.UUID,
        page_number: int,
    ) -> list[DocumentChunk]:
        statement = (
            select(DocumentChunk)
            .where(
                DocumentChunk.document_id == document_id,
                DocumentChunk.page_number == page_number,
            )
            .order_by(DocumentChunk.chunk_index)
        )
        return list((await self._db.scalars(statement)).all())
