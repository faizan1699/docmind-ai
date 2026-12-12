"""Authentication service: registration, sign-in, rotation and revocation.

Business rules live here, not in the HTTP layer. The route module only
translates between HTTP (cookies, headers, status codes) and these functions.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import (
    AccountLockedError,
    ConflictError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from app.core.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.models.user import RefreshToken, User
from app.repositories.refresh_tokens import RefreshTokenRepository
from app.repositories.users import UserRepository

logger = logging.getLogger("app.auth")


@dataclass(slots=True)
class IssuedSession:
    user: User
    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime

    @property
    def expires_in(self) -> int:
        return max(0, int((self.access_expires_at - datetime.now(tz=UTC)).total_seconds()))


def _now() -> datetime:
    return datetime.now(tz=UTC)


def _as_utc(value: datetime) -> datetime:
    """SQLite drops timezone info; treat naive values as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _short(value: str | None, limit: int) -> str | None:
    if not value:
        return None
    return value[:limit]


def _lockout_error(seconds: int) -> AccountLockedError:
    minutes = max(1, (seconds + 59) // 60)
    return AccountLockedError(
        f"Too many failed sign-in attempts. Try again in {minutes} minute(s).",
        details={"retry_after_seconds": seconds},
        headers={"Retry-After": str(seconds)},
    )


async def _issue_session(
    db: AsyncSession,
    user: User,
    *,
    user_agent: str | None,
    ip_address: str | None,
) -> IssuedSession:
    settings = get_settings()
    now = _now()
    refresh_expires_at = now + timedelta(days=settings.refresh_token_ttl_days)
    refresh_token = generate_opaque_token()

    RefreshTokenRepository(db).add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_opaque_token(refresh_token),
            expires_at=refresh_expires_at,
            user_agent=_short(user_agent, 255),
            ip_address=_short(ip_address, 45),
        )
    )

    access_token, access_expires_at = create_access_token(str(user.id), role=user.role.value)
    return IssuedSession(
        user=user,
        access_token=access_token,
        access_expires_at=access_expires_at,
        refresh_token=refresh_token,
        refresh_expires_at=refresh_expires_at,
    )


async def register(
    db: AsyncSession,
    *,
    email: str,
    name: str,
    password: str,
    user_agent: str | None,
    ip_address: str | None,
) -> IssuedSession:
    users = UserRepository(db)
    if await users.get_by_email(email) is not None:
        raise ConflictError("An account with this email already exists.")

    password_hash = await run_in_threadpool(hash_password, password)
    user = await users.create(email=email, name=name, password_hash=password_hash)
    user.last_login_at = _now()
    session = await _issue_session(db, user, user_agent=user_agent, ip_address=ip_address)

    try:
        await db.commit()
    except IntegrityError as exc:
        # A concurrent registration won the unique-index race.
        await db.rollback()
        raise ConflictError("An account with this email already exists.") from exc
    return session


async def login(
    db: AsyncSession,
    *,
    email: str,
    password: str,
    user_agent: str | None,
    ip_address: str | None,
) -> IssuedSession:
    settings = get_settings()
    users = UserRepository(db)
    user = await users.get_by_email(email, for_update=True)

    if user is None:
        # Burn the same Argon2 work as a real check to avoid leaking which
        # addresses have accounts through response timing.
        await run_in_threadpool(verify_dummy_password, password)
        raise InvalidCredentialsError()

    now = _now()
    if user.locked_until is not None:
        locked_until = _as_utc(user.locked_until)
        if locked_until > now:
            raise _lockout_error(max(1, int((locked_until - now).total_seconds())))
        # The lock expired: start a fresh attempt window.
        user.locked_until = None
        user.failed_login_attempts = 0

    password_ok = await run_in_threadpool(verify_password, password, user.password_hash)
    if not password_ok or not user.is_active:
        user.failed_login_attempts = (user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= settings.max_login_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            await db.commit()
            raise _lockout_error(settings.login_lockout_minutes * 60)
        await db.commit()
        raise InvalidCredentialsError()

    if needs_rehash(user.password_hash):
        user.password_hash = await run_in_threadpool(hash_password, password)
    user.failed_login_attempts = 0
    user.locked_until = None
    user.last_login_at = now

    session = await _issue_session(db, user, user_agent=user_agent, ip_address=ip_address)
    await db.commit()
    return session


async def rotate_refresh_token(
    db: AsyncSession,
    *,
    refresh_token: str,
    user_agent: str | None,
    ip_address: str | None,
) -> IssuedSession:
    tokens = RefreshTokenRepository(db)
    record = await tokens.get_by_hash(hash_opaque_token(refresh_token), for_update=True)
    now = _now()

    if record is None:
        raise InvalidTokenError("Refresh token is invalid. Please sign in again.")

    if record.revoked_at is not None:
        # Re-use of a rotated or logged-out token means either theft or a
        # replay: revoke the whole user session family and force a new login.
        await tokens.revoke_all_active(record.user_id, revoked_at=now)
        await db.commit()
        logger.warning("Refresh token reuse detected for user %s", record.user_id)
        raise InvalidTokenError("Refresh token has already been used. Please sign in again.")

    if _as_utc(record.expires_at) <= now:
        record.revoked_at = now
        await db.commit()
        raise InvalidTokenError("Refresh token has expired. Please sign in again.")

    user = await UserRepository(db).get_by_id(record.user_id)
    if user is None or not user.is_active:
        record.revoked_at = now
        await db.commit()
        raise InvalidTokenError("Account is not available. Please sign in again.")

    settings = get_settings()
    new_refresh = generate_opaque_token()
    new_record = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        token_hash=hash_opaque_token(new_refresh),
        expires_at=now + timedelta(days=settings.refresh_token_ttl_days),
        user_agent=_short(user_agent, 255),
        ip_address=_short(ip_address, 45),
    )
    tokens.add(new_record)
    record.revoked_at = now
    record.replaced_by_id = new_record.id

    access_token, access_expires_at = create_access_token(str(user.id), role=user.role.value)
    await db.commit()

    return IssuedSession(
        user=user,
        access_token=access_token,
        access_expires_at=access_expires_at,
        refresh_token=new_refresh,
        refresh_expires_at=new_record.expires_at,
    )


async def logout(db: AsyncSession, *, refresh_token: str | None) -> None:
    """Idempotently revoke the presented refresh token."""
    if not refresh_token:
        return
    tokens = RefreshTokenRepository(db)
    record = await tokens.get_by_hash(hash_opaque_token(refresh_token))
    if record is not None and record.revoked_at is None:
        record.revoked_at = _now()
        await db.commit()
