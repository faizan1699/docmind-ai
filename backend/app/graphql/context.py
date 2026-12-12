"""Per-request GraphQL execution context."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from app.models.user import User


class GraphQLContext(TypedDict):
    """Context injected into every resolver.

    A plain dict (TypedDict) is used because Strawberry merges it with its own
    request/response/background-task keys, which keeps FastAPI's `Depends`
    injection for the database session working. ``user`` is resolved from a
    bearer token when present and is ``None`` for anonymous requests.
    """

    request: Request
    db: AsyncSession
    user: User | None
