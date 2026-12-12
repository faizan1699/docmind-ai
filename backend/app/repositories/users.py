"""User persistence queries scoped to authentication use cases."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User


class UserRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_by_id(self, user_id: uuid.UUID) -> User | None:
        return await self._db.get(User, user_id)

    async def get_by_email(self, email: str, *, for_update: bool = False) -> User | None:
        statement = select(User).where(User.email == email)
        if for_update:
            # Serialises concurrent sign-in attempts so the failure counter
            # cannot be lost to a race. SQLite ignores this clause in tests.
            statement = statement.with_for_update()
        return await self._db.scalar(statement)

    async def create(self, *, email: str, name: str, password_hash: str) -> User:
        user = User(email=email, name=name, password_hash=password_hash)
        self._db.add(user)
        await self._db.flush()
        return user
