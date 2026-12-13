"""Shared pytest fixtures.

The environment is configured *before* importing the application so settings
and the engine bind to the in-memory SQLite database used by tests.

Imports after the environment block are intentional; E402 is therefore ignored
for this file only.
"""

# ruff: noqa: E402

from __future__ import annotations

import atexit
import os
import shutil
import tempfile

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["SECRET_KEY"] = "test-secret-key-with-at-least-32-characters"
os.environ["RATE_LIMIT_ENABLED"] = "false"
os.environ["INGESTION_EAGER"] = "true"
os.environ["EMBEDDING_PROVIDER"] = "deterministic"
os.environ["EMBEDDING_DIMENSIONS"] = "256"
os.environ["EMBEDDING_BATCH_SIZE"] = "2"
os.environ["VECTOR_STORE_BACKEND"] = "memory"
os.environ["LLM_PROVIDER"] = "extractive"

_TEST_STORAGE = tempfile.mkdtemp(prefix="docmind-test-storage-")
os.environ["STORAGE_DIR"] = _TEST_STORAGE
atexit.register(shutil.rmtree, _TEST_STORAGE, ignore_errors=True)

from collections.abc import AsyncIterator

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal, dispose_engine, engine
from app.main import app
from app.models import (
    AuthToken,
    Base,
    Collection,
    Conversation,
    Document,
    DocumentChunk,
    Message,
    RefreshToken,
    User,
    collection_documents,
    conversation_documents,
)
from app.services.vector_store import clear_memory_vectors


@pytest_asyncio.fixture(scope="session", autouse=True)
async def _database() -> AsyncIterator[None]:
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await dispose_engine()


@pytest_asyncio.fixture(autouse=True)
async def _clean_tables() -> AsyncIterator[None]:
    """Keep tests independent: remove rows created by each test."""
    yield
    async with AsyncSessionLocal() as session:
        await session.execute(delete(Message))
        await session.execute(delete(conversation_documents))
        await session.execute(delete(Conversation))
        await session.execute(delete(collection_documents))
        await session.execute(delete(Collection))
        await session.execute(delete(DocumentChunk))
        await session.execute(delete(Document))
        await session.execute(delete(RefreshToken))
        await session.execute(delete(AuthToken))
        await session.execute(delete(User))
        await session.commit()
    clear_memory_vectors()


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with AsyncSessionLocal() as db_session:
        yield db_session


@pytest_asyncio.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http_client:
        yield http_client
