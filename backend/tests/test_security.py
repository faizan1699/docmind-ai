"""Password hashing and token primitives."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.core.security import (
    TokenError,
    TokenExpiredError,
    TokenType,
    create_access_token,
    decode_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    needs_rehash,
    verify_password,
)


def test_password_hash_is_salted_and_verifiable() -> None:
    password = "correct horse battery staple"
    first = hash_password(password)
    second = hash_password(password)

    assert first != second
    assert password not in first
    assert first.startswith("$argon2")
    assert verify_password(password, first)
    assert verify_password(password, second)


def test_password_verification_rejects_wrong_input() -> None:
    password_hash = hash_password("s3cret-password")

    assert not verify_password("wrong-password", password_hash)
    assert not verify_password("s3cret-password", "not-a-valid-hash")
    assert needs_rehash(password_hash) is False


def test_access_token_roundtrip() -> None:
    token, expires_at = create_access_token("user-123", role="user")

    payload = decode_token(token)

    assert payload.sub == "user-123"
    assert payload.role == "user"
    assert payload.type is TokenType.ACCESS
    assert payload.exp > payload.iat
    assert expires_at.timestamp() == pytest.approx(payload.exp, abs=1)


def test_refresh_token_cannot_be_used_as_access_token() -> None:
    token, _ = create_access_token("user-123")

    with pytest.raises(TokenError):
        decode_token(token, expected_type=TokenType.REFRESH)


def test_expired_token_is_rejected() -> None:
    token, _ = create_access_token("user-123", expires_delta=timedelta(seconds=-10))

    with pytest.raises(TokenExpiredError):
        decode_token(token)


def test_tampered_token_is_rejected() -> None:
    token, _ = create_access_token("user-123")

    with pytest.raises(TokenError):
        decode_token(f"{token}tampered")


def test_opaque_tokens_are_unique_and_hash_to_stable_digests() -> None:
    first = generate_opaque_token()
    second = generate_opaque_token()

    assert first != second
    assert hash_opaque_token(first) == hash_opaque_token(first)
    assert len(hash_opaque_token(first)) == 64
