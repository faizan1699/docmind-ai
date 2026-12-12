"""Authentication endpoints.

Access tokens are returned in JSON and kept in memory by the browser client.
Refresh tokens live in an HttpOnly, SameSite=Lax cookie scoped to this router,
so they never touch JavaScript and are not sent to the GraphQL endpoint.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser, auth_rate_limit, verify_allowed_origin
from app.core.config import get_settings
from app.core.database import get_db
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    UserPublic,
)
from app.services import auth_service
from app.services.auth_service import IssuedSession

REFRESH_COOKIE_NAME = "docmind_refresh"

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    dependencies=[Depends(auth_rate_limit)],
)


def _cookie_path() -> str:
    return f"{get_settings().api_v1_prefix}/auth"


def _set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=token,
        max_age=settings.refresh_token_ttl_days * 24 * 60 * 60,
        path=_cookie_path(),
        secure=settings.is_production,
        httponly=True,
        samesite="lax",
    )


def _clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=_cookie_path(),
        secure=settings.is_production,
        httponly=True,
        samesite="lax",
    )


def _request_meta(request: Request) -> tuple[str | None, str | None]:
    user_agent = request.headers.get("user-agent")
    ip_address = request.client.host if request.client else None
    return user_agent, ip_address


def _to_response(session: IssuedSession) -> AuthResponse:
    return AuthResponse(
        access_token=session.access_token,
        expires_in=session.expires_in,
        user=UserPublic.model_validate(session.user),
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=AuthResponse,
    responses={409: {"description": "An account with this email already exists."}},
    summary="Create an account and start a session",
)
async def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    user_agent, ip_address = _request_meta(request)
    session = await auth_service.register(
        db,
        email=str(payload.email),
        name=payload.name,
        password=payload.password,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, session.refresh_token)
    return _to_response(session)


@router.post(
    "/login",
    response_model=AuthResponse,
    responses={
        401: {"description": "Email or password is incorrect."},
        429: {"description": "Rate limited or account temporarily locked."},
    },
    summary="Sign in",
)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthResponse:
    user_agent, ip_address = _request_meta(request)
    session = await auth_service.login(
        db,
        email=str(payload.email),
        password=payload.password,
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, session.refresh_token)
    return _to_response(session)


@router.post(
    "/refresh",
    response_model=AuthResponse,
    dependencies=[Depends(verify_allowed_origin)],
    responses={401: {"description": "Refresh token is missing, expired or re-used."}},
    summary="Rotate the refresh token and issue a new access token",
)
async def refresh(
    request: Request,
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> AuthResponse:
    user_agent, ip_address = _request_meta(request)
    session = await auth_service.rotate_refresh_token(
        db,
        refresh_token=refresh_token or "",
        user_agent=user_agent,
        ip_address=ip_address,
    )
    _set_refresh_cookie(response, session.refresh_token)
    return _to_response(session)


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(verify_allowed_origin)],
    summary="Revoke the current session",
)
async def logout(
    response: Response,
    db: Annotated[AsyncSession, Depends(get_db)],
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE_NAME)] = None,
) -> MessageResponse:
    await auth_service.logout(db, refresh_token=refresh_token)
    _clear_refresh_cookie(response)
    return MessageResponse(message="Signed out.")


@router.get(
    "/me",
    response_model=UserPublic,
    summary="Current user profile",
)
async def me(current_user: CurrentUser) -> UserPublic:
    return UserPublic.model_validate(current_user)
