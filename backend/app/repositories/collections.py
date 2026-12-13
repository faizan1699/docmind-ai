"""Ownership-scoped collection queries."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.collection import Collection


class CollectionRepository:
    """SQL queries for collections, always scoped by owner."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    def add(self, collection: Collection) -> None:
        self._db.add(collection)

    async def get_owned(
        self,
        collection_id: uuid.UUID,
        owner_id: uuid.UUID,
    ) -> Collection | None:
        return await self._db.scalar(
            select(Collection)
            .where(
                Collection.id == collection_id,
                Collection.owner_id == owner_id,
            )
            .options(selectinload(Collection.documents))
        )

    async def list_owned(
        self,
        owner_id: uuid.UUID,
        *,
        page: int,
        page_size: int,
        search: str | None = None,
    ) -> tuple[list[Collection], int]:
        conditions = [Collection.owner_id == owner_id]
        if search:
            conditions.append(
                or_(
                    Collection.name.icontains(search, autoescape=True),
                    Collection.description.icontains(search, autoescape=True),
                )
            )
        total = await self._db.scalar(
            select(func.count()).select_from(Collection).where(*conditions)
        )
        statement = (
            select(Collection)
            .where(*conditions)
            .options(selectinload(Collection.documents))
            .order_by(Collection.created_at.desc(), Collection.id.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        items = list((await self._db.scalars(statement)).all())
        return items, int(total or 0)
