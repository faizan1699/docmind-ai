"""FastAPI router mounting the Strawberry GraphQL application."""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from strawberry.fastapi import GraphQLRouter

from app.api.deps import resolve_optional_user
from app.core.config import get_settings
from app.core.database import get_db
from app.graphql.context import GraphQLContext
from app.graphql.schema import schema


async def get_context(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict[str, Any]:
    user = await resolve_optional_user(request, db)
    context: GraphQLContext = {"request": request, "db": db, "user": user}
    return cast(dict[str, Any], context)


_settings = get_settings()

graphql_router: GraphQLRouter = GraphQLRouter(
    schema,
    context_getter=get_context,
    graphql_ide="graphiql" if _settings.docs_enabled else None,
    path=_settings.graphql_path,
)
