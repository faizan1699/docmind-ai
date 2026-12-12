"""Declarative base, naming conventions and shared column mixins."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, MetaData, Uuid, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class UUIDMixin:
    """UUID primary key generated in Python (portable across databases)."""

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def enum_type(
    enum_cls: type[enum.Enum],
    name: str,
    *,
    length: int = 32,
) -> Enum:
    """Portable enum column: VARCHAR + CHECK constraint instead of a PG type.

    Native PostgreSQL enums are painful to evolve (adding a value requires a
    migration with ``ALTER TYPE``) and complicate SQLite-backed tests. A
    varchar with an enumerated check keeps validation at the database level
    while remaining fully portable.

    ``values_callable`` ensures the *values* (``user``) are stored rather than
    the member names (``USER``).
    """
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        validate_strings=True,
        values_callable=lambda members: [member.value for member in members],
    )


__all__ = ["Base", "TimestampMixin", "UUIDMixin", "enum_type"]
