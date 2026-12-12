"""Phase 2 authentication behaviour: sessions, rotation, lockout, CSRF."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_opaque_token
from app.models import RefreshToken, User

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
REFRESH_URL = "/api/v1/auth/refresh"
LOGOUT_URL = "/api/v1/auth/logout"
ME_URL = "/api/v1/auth/me"
COOKIE = "docmind_refresh"
PASSWORD = "S3cure-passphrase!"


def _payload(email: str, **overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"email": email, "name": "Ada Lovelace", "password": PASSWORD}
    payload.update(overrides)
    return payload


async def _register(client: AsyncClient, email: str, **overrides: Any) -> Response:
    return await client.post(REGISTER_URL, json=_payload(email, **overrides))


async def test_register_creates_session_and_secure_cookie(client: AsyncClient) -> None:
    response = await _register(client, "Owner@Example.COM", name="  Ada   Lovelace ")

    assert response.status_code == 201
    body = response.json()
    assert body["token_type"] == "bearer"
    assert 0 < body["expires_in"] <= 30 * 60
    assert body["user"]["email"] == "owner@example.com"
    assert body["user"]["name"] == "Ada Lovelace"
    assert body["user"]["role"] == "user"
    assert body["user"]["is_verified"] is False
    assert "password" not in body["user"]

    cookie_header = response.headers["set-cookie"]
    assert COOKIE in cookie_header
    assert "HttpOnly" in cookie_header
    assert "Path=/api/v1/auth" in cookie_header
    assert "SameSite=lax" in cookie_header
    assert client.cookies.get(COOKIE)


async def test_register_rejects_duplicate_email_case_insensitively(client: AsyncClient) -> None:
    assert (await _register(client, "duplicate@example.com")).status_code == 201

    response = await _register(client, "Duplicate@Example.com")

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


async def test_register_rejects_weak_password(client: AsyncClient) -> None:
    response = await _register(client, "weak@example.com", password="short1")
    assert response.status_code == 422
    details = response.json()["error"]["details"]
    assert any(item["field"] == "password" for item in details)

    response = await _register(client, "weak@example.com", password="onlylettershere")
    assert response.status_code == 422


async def test_login_and_me_roundtrip(client: AsyncClient) -> None:
    await _register(client, "login@example.com")

    response = await client.post(
        LOGIN_URL, json={"email": "login@example.com", "password": PASSWORD}
    )

    assert response.status_code == 200
    access_token = response.json()["access_token"]
    assert response.json()["user"]["email"] == "login@example.com"

    me = await client.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})

    assert me.status_code == 200
    assert me.json()["email"] == "login@example.com"


async def test_login_rejects_unknown_email_and_wrong_password(client: AsyncClient) -> None:
    unknown = await client.post(
        LOGIN_URL, json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert unknown.status_code == 401
    assert unknown.json()["error"]["code"] == "invalid_credentials"

    await _register(client, "known@example.com")
    wrong = await client.post(
        LOGIN_URL, json={"email": "known@example.com", "password": "Wr0ng-password"}
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"


async def test_account_locks_after_repeated_failures(client: AsyncClient) -> None:
    await _register(client, "lockme@example.com")
    bad = {"email": "lockme@example.com", "password": "Wr0ng-password"}

    for _ in range(4):
        assert (await client.post(LOGIN_URL, json=bad)).status_code == 401

    locked = await client.post(LOGIN_URL, json=bad)
    assert locked.status_code == 429
    assert locked.json()["error"]["code"] == "account_locked"
    assert int(locked.headers["Retry-After"]) > 0

    still_locked = await client.post(
        LOGIN_URL, json={"email": "lockme@example.com", "password": PASSWORD}
    )
    assert still_locked.status_code == 429
    assert still_locked.json()["error"]["code"] == "account_locked"


async def test_me_requires_a_valid_access_token(client: AsyncClient) -> None:
    missing = await client.get(ME_URL)
    assert missing.status_code == 401
    assert missing.json()["error"]["code"] == "invalid_token"
    assert missing.headers["WWW-Authenticate"] == "Bearer"

    invalid = await client.get(ME_URL, headers={"Authorization": "Bearer not-a-jwt"})
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_token"


async def test_refresh_rotates_and_revokes_the_old_token(
    client: AsyncClient, session: AsyncSession
) -> None:
    registered = await _register(client, "rotate@example.com")
    user_id = uuid.UUID(registered.json()["user"]["id"])
    old_token = client.cookies.get(COOKIE)

    response = await client.post(REFRESH_URL)

    assert response.status_code == 200
    new_token = client.cookies.get(COOKIE)
    assert new_token and new_token != old_token
    assert response.json()["access_token"]

    records = (await session.scalars(select(RefreshToken))).all()
    old_record = next(r for r in records if r.token_hash == hash_opaque_token(old_token or ""))
    assert old_record.revoked_at is not None
    assert old_record.replaced_by_id is not None
    assert any(r.token_hash == hash_opaque_token(new_token or "") for r in records)
    assert all(r.user_id == user_id for r in records)
    assert old_token not in old_record.token_hash


async def test_refresh_reuse_revokes_the_whole_session_family(client: AsyncClient) -> None:
    await _register(client, "reuse@example.com")
    old_token = client.cookies.get(COOKIE)

    assert (await client.post(REFRESH_URL)).status_code == 200
    new_token = client.cookies.get(COOKIE)
    assert new_token != old_token

    client.cookies.set(COOKIE, old_token or "", path="/api/v1/auth")
    replay = await client.post(REFRESH_URL)
    assert replay.status_code == 401
    assert replay.json()["error"]["code"] == "invalid_token"

    client.cookies.set(COOKIE, new_token or "", path="/api/v1/auth")
    after_family_revoke = await client.post(REFRESH_URL)
    assert after_family_revoke.status_code == 401


async def test_logout_revokes_the_refresh_token(client: AsyncClient) -> None:
    await _register(client, "logout@example.com")
    old_token = client.cookies.get(COOKIE)

    response = await client.post(LOGOUT_URL)

    assert response.status_code == 200
    assert client.cookies.get(COOKIE) is None

    client.cookies.set(COOKIE, old_token or "", path="/api/v1/auth")
    assert (await client.post(REFRESH_URL)).status_code == 401


async def test_refresh_requires_a_cookie(client: AsyncClient) -> None:
    response = await client.post(REFRESH_URL)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_refresh_rejects_untrusted_origin(client: AsyncClient) -> None:
    await _register(client, "csrf@example.com")

    blocked = await client.post(REFRESH_URL, headers={"Origin": "http://evil.example"})

    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "forbidden"

    allowed = await client.post(REFRESH_URL, headers={"Origin": "http://localhost:3000"})
    assert allowed.status_code == 200


async def test_expired_refresh_token_is_rejected(
    client: AsyncClient, session: AsyncSession
) -> None:
    await _register(client, "expired@example.com")
    records = (await session.scalars(select(RefreshToken))).all()
    for record in records:
        record.expires_at = datetime.now(tz=UTC) - timedelta(minutes=1)
    await session.commit()

    response = await client.post(REFRESH_URL)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_inactive_account_cannot_authenticate(
    client: AsyncClient, session: AsyncSession
) -> None:
    registered = await _register(client, "inactive@example.com")
    access_token = registered.json()["access_token"]
    user = await session.get(User, uuid.UUID(registered.json()["user"]["id"]))
    assert user is not None
    user.is_active = False
    await session.commit()

    me = await client.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"})
    assert me.status_code == 401

    login = await client.post(
        LOGIN_URL, json={"email": "inactive@example.com", "password": PASSWORD}
    )
    assert login.status_code == 401
    assert login.json()["error"]["code"] == "invalid_credentials"


async def test_password_and_refresh_tokens_are_hashed_at_rest(
    client: AsyncClient, session: AsyncSession
) -> None:
    await _register(client, "storage@example.com")
    raw_refresh = client.cookies.get(COOKIE) or ""

    user = await session.scalar(select(User).where(User.email == "storage@example.com"))
    assert user is not None
    assert user.password_hash.startswith("$argon2")
    assert PASSWORD not in user.password_hash

    record = await session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_opaque_token(raw_refresh))
    )
    assert record is not None
    assert record.token_hash != raw_refresh
