"""Shared FastAPI dependencies: database session, bearer auth and limits."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, InvalidTokenError
from app.core.rate_limit import enforce_rate_limit
from app.core.security import TokenError, TokenExpiredError, decode_token
from app.models.user import User

_WWW_AUTHENTICATE = {"WWW-Authenticate": "Bearer"}


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if not header:
        return None
    scheme, _, credentials = header.partition(" ")
    if scheme.lower() != "bearer" or not credentials.strip():
        return None
    return credentials.strip()


async def get_current_user(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """Resolve the access token to an active user or raise 401."""
    token = _bearer_token(request)
    if token is None:
        raise InvalidTokenError(
            "Authentication is required.",
            headers=_WWW_AUTHENTICATE,
        )

    try:
        payload = decode_token(token)
    except TokenExpiredError as exc:
        raise InvalidTokenError(
            "Your session has expired. Please sign in again.",
            headers=_WWW_AUTHENTICATE,
        ) from exc
    except TokenError as exc:
        raise InvalidTokenError(
            "The access token is invalid.",
            headers=_WWW_AUTHENTICATE,
        ) from exc

    try:
        user_id = uuid.UUID(payload.sub)
    except ValueError as exc:
        raise InvalidTokenError(
            "The access token is invalid.",
            headers=_WWW_AUTHENTICATE,
        ) from exc

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise InvalidTokenError(
            "The account is not available.",
            headers=_WWW_AUTHENTICATE,
        )
    return user


async def resolve_optional_user(request: Request, db: AsyncSession) -> User | None:
    """Resolve a bearer token for GraphQL without raising on anonymous requests."""
    token = _bearer_token(request)
    if token is None:
        return None
    try:
        payload = decode_token(token)
        user_id = uuid.UUID(payload.sub)
    except (TokenError, ValueError):
        return None
    user = await db.get(User, user_id)
    return user if user is not None and user.is_active else None


CurrentUser = Annotated[User, Depends(get_current_user)]


async def auth_rate_limit(request: Request) -> None:
    """Per-IP, per-endpoint fixed window for authentication routes."""
    client_ip = request.client.host if request.client else "unknown"
    await enforce_rate_limit(
        f"docmind:rl:auth:{client_ip}:{request.url.path}",
        limit=get_settings().auth_rate_limit_per_minute,
    )


async def chat_rate_limit(user: CurrentUser) -> None:
    """Per-user window for paid chat completions."""
    await enforce_rate_limit(
        f"docmind:rl:chat:{user.id}",
        limit=get_settings().chat_rate_limit_per_minute,
    )


async def verify_allowed_origin(request: Request) -> None:
    """CSRF defence for cookie-authenticated state changes.

    Requests without an Origin header (server-to-server) are allowed; browser
    requests must originate from an explicitly configured frontend origin.
    """
    origin = request.headers.get("origin")
    if origin is None:
        return
    allowed = {value.rstrip("/") for value in get_settings().cors_origins}
    if origin.rstrip("/") not in allowed:
        raise ForbiddenError("The request origin is not allowed.")


__all__ = [
    "CurrentUser",
    "auth_rate_limit",
    "chat_rate_limit",
    "get_current_user",
    "get_db",
    "resolve_optional_user",
    "verify_allowed_origin",
]
