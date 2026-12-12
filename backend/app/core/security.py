"""Password hashing and JWT primitives.

Access tokens are short-lived JWTs. Refresh tokens are opaque random strings;
only their SHA-256 digest is persisted, which makes database leaks far less
damaging (Phase 2 wires the persistence layer).
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings


class TokenType(StrEnum):
    ACCESS = "access"
    REFRESH = "refresh"


class TokenError(Exception):
    """Raised when a JWT is missing, malformed, expired or of the wrong type."""


class TokenExpiredError(TokenError):
    """Raised when a JWT has expired."""


class TokenPayload(BaseModel):
    sub: str
    type: TokenType
    role: str | None = None
    jti: str
    iat: int
    exp: int


_hasher = PasswordHasher()
# Pre-computed hash used to equalise timing when a user does not exist.
_DUMMY_HASH = _hasher.hash("docmind-timing-equalisation-placeholder")


def hash_password(password: str) -> str:
    """Hash a plaintext password with Argon2id."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time password verification that never raises on bad input."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


def verify_dummy_password(password: str) -> None:
    """Burn the same CPU time as a real verification (user enumeration guard)."""
    verify_password(password, _DUMMY_HASH)


def needs_rehash(password_hash: str) -> bool:
    """Whether a stored hash should be upgraded on next successful login."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def create_access_token(
    subject: str,
    *,
    role: str | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, datetime]:
    """Create a signed access token, returning ``(token, expires_at)``."""
    settings = get_settings()
    now = datetime.now(tz=UTC)
    expires_at = now + (expires_delta or timedelta(minutes=settings.access_token_ttl_minutes))
    payload = {
        "sub": subject,
        "type": TokenType.ACCESS.value,
        "role": role,
        "jti": uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    return token, expires_at


def decode_token(token: str, *, expected_type: TokenType = TokenType.ACCESS) -> TokenPayload:
    """Decode and validate a JWT, raising :class:`TokenError` on failure."""
    settings = get_settings()
    try:
        raw = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "exp", "iat", "type", "jti"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("Token has expired") from exc
    except jwt.PyJWTError as exc:
        raise TokenError("Token is invalid") from exc

    try:
        payload = TokenPayload.model_validate(raw)
    except ValidationError as exc:
        raise TokenError("Token payload is invalid") from exc

    if payload.type is not expected_type:
        raise TokenError(f"Expected a {expected_type.value} token")
    return payload


def generate_opaque_token(nbytes: int = 48) -> str:
    """Generate a high-entropy opaque token (refresh / verification / reset)."""
    return secrets.token_urlsafe(nbytes)


def hash_opaque_token(token: str) -> str:
    """Deterministic digest used for storage and lookup of opaque tokens."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
