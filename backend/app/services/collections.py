"""Collection lifecycle with owner-scoped document membership."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.models.collection import Collection
from app.repositories.collections import CollectionRepository
from app.services.documents import load_indexed_documents

MAX_PAGE_SIZE = 50
MAX_NAME_LENGTH = 120
MAX_DESCRIPTION_LENGTH = 2_000


def _clean_name(name: str) -> str:
    cleaned = name.strip()
    if not cleaned:
        raise BadRequestError("Collection name must not be empty.")
    if len(cleaned) > MAX_NAME_LENGTH:
        raise BadRequestError(f"Collection names must be at most {MAX_NAME_LENGTH} characters.")
    return cleaned


def _clean_description(description: str | None) -> str | None:
    if description is None:
        return None
    cleaned = description.strip()
    if len(cleaned) > MAX_DESCRIPTION_LENGTH:
        raise BadRequestError(
            f"Collection descriptions must be at most {MAX_DESCRIPTION_LENGTH} characters."
        )
    return cleaned or None


async def list_collections(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    page: int = 1,
    page_size: int = 20,
    search: str | None = None,
) -> tuple[list[Collection], int, int, int, bool]:
    page = max(1, page)
    page_size = min(max(1, page_size), MAX_PAGE_SIZE)
    needle = search.strip() if search else None
    items, total = await CollectionRepository(db).list_owned(
        owner_id,
        page=page,
        page_size=page_size,
        search=needle,
    )
    return items, total, page, page_size, page * page_size < total


async def get_collection(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    collection_id: uuid.UUID,
) -> Collection:
    collection = await CollectionRepository(db).get_owned(collection_id, owner_id)
    if collection is None:
        raise NotFoundError("Collection not found.")
    return collection


async def create_collection(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    name: str,
    description: str | None = None,
    document_ids: Sequence[uuid.UUID] | None = None,
) -> Collection:
    documents = await load_indexed_documents(
        db,
        owner_id=owner_id,
        document_ids=document_ids or [],
    )
    collection = Collection(
        owner_id=owner_id,
        name=_clean_name(name),
        description=_clean_description(description),
    )
    collection.documents = documents
    CollectionRepository(db).add(collection)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("A collection with that name already exists.") from exc
    return await get_collection(db, owner_id=owner_id, collection_id=collection.id)


async def update_collection(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    collection_id: uuid.UUID,
    name: str | None = None,
    description: str | None = None,
    document_ids: Sequence[uuid.UUID] | None = None,
) -> Collection:
    collection = await get_collection(db, owner_id=owner_id, collection_id=collection_id)
    if name is not None:
        collection.name = _clean_name(name)
    if description is not None:
        collection.description = _clean_description(description)
    if document_ids is not None:
        collection.documents = await load_indexed_documents(
            db,
            owner_id=owner_id,
            document_ids=document_ids,
        )
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictError("A collection with that name already exists.") from exc
    return await get_collection(db, owner_id=owner_id, collection_id=collection_id)


async def delete_collection(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    collection_id: uuid.UUID,
) -> None:
    collection = await get_collection(db, owner_id=owner_id, collection_id=collection_id)
    await db.delete(collection)
    await db.commit()


__all__ = [
    "create_collection",
    "delete_collection",
    "get_collection",
    "list_collections",
    "update_collection",
]
