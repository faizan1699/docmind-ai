"""Per-request GraphQL execution context."""

from __future__ import annotations

from typing import TypedDict

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession


class GraphQLContext(TypedDict):
    """Context injected into every resolver.

    A plain dict (TypedDict) is used because Strawberry merges it with its own
    request/response/background-task keys, which keeps FastAPI's `Depends`
    injection for the database session working.
    """

    request: Request
    db: AsyncSession
