"""Vector storage adapters for chunk embeddings.

Chroma is the production backend. A process-local memory store is provided for
tests and offline development; it implements the same owner/document filtering
semantics so services do not branch on the backend.
"""

from __future__ import annotations

import asyncio
import logging
import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings

logger = logging.getLogger("app.vectors")

_READ_BATCH = 100


class VectorStoreError(Exception):
    """The vector backend is unavailable or rejected a request."""

    def __init__(self, message: str = "Vector index is temporarily unavailable.") -> None:
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class VectorRecord:
    """One chunk embedding plus the metadata needed for citations."""

    id: str
    embedding: tuple[float, ...]
    text: str
    owner_id: uuid.UUID
    document_id: uuid.UUID
    chunk_index: int
    page_number: int
    filename: str


@dataclass(frozen=True, slots=True)
class VectorMatch:
    id: str
    text: str
    document_id: uuid.UUID
    chunk_index: int
    page_number: int
    filename: str
    score: float


class VectorStore(Protocol):
    """Owner-scoped vector storage used by indexing and search."""

    collection_name: str

    async def upsert(self, records: Sequence[VectorRecord]) -> None: ...

    async def delete_document(self, *, owner_id: uuid.UUID, document_id: uuid.UUID) -> None: ...

    async def query(
        self,
        *,
        owner_id: uuid.UUID,
        embedding: Sequence[float],
        top_k: int,
        min_score: float = 0.0,
        document_ids: Sequence[uuid.UUID] | None = None,
    ) -> list[VectorMatch]: ...

    async def count(
        self,
        *,
        owner_id: uuid.UUID,
        document_id: uuid.UUID | None = None,
    ) -> int: ...

    async def ping(self) -> None: ...


def _validate_embedding(embedding: Sequence[float]) -> tuple[float, ...]:
    if not embedding or not all(math.isfinite(value) for value in embedding):
        raise VectorStoreError("An embedding vector was empty or invalid.")
    return tuple(float(value) for value in embedding)


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (left_norm * right_norm)))


class MemoryVectorStore:
    """Process-local store for tests and single-process development."""

    def __init__(self, collection_name: str) -> None:
        self.collection_name = collection_name
        self._records: dict[str, VectorRecord] = {}

    async def upsert(self, records: Sequence[VectorRecord]) -> None:
        for record in records:
            _validate_embedding(record.embedding)
            self._records[record.id] = record

    async def delete_document(self, *, owner_id: uuid.UUID, document_id: uuid.UUID) -> None:
        stale = [
            record_id
            for record_id, record in self._records.items()
            if record.owner_id == owner_id and record.document_id == document_id
        ]
        for record_id in stale:
            del self._records[record_id]

    async def query(
        self,
        *,
        owner_id: uuid.UUID,
        embedding: Sequence[float],
        top_k: int,
        min_score: float = 0.0,
        document_ids: Sequence[uuid.UUID] | None = None,
    ) -> list[VectorMatch]:
        vector = _validate_embedding(embedding)
        allowed_documents = set(document_ids) if document_ids is not None else None
        matches: list[VectorMatch] = []
        for record in self._records.values():
            if record.owner_id != owner_id:
                continue
            if allowed_documents is not None and record.document_id not in allowed_documents:
                continue
            score = _cosine(vector, record.embedding)
            if score < min_score:
                continue
            matches.append(
                VectorMatch(
                    id=record.id,
                    text=record.text,
                    document_id=record.document_id,
                    chunk_index=record.chunk_index,
                    page_number=record.page_number,
                    filename=record.filename,
                    score=score,
                )
            )
        matches.sort(key=lambda match: (-match.score, match.id))
        return matches[: max(1, top_k)]

    async def count(
        self,
        *,
        owner_id: uuid.UUID,
        document_id: uuid.UUID | None = None,
    ) -> int:
        return sum(
            1
            for record in self._records.values()
            if record.owner_id == owner_id
            and (document_id is None or record.document_id == document_id)
        )

    async def ping(self) -> None:
        return None

    def clear(self) -> None:
        self._records.clear()


class ChromaVectorStore:
    """Chroma adapter.

    The official thin client is synchronous, so every call is dispatched to a
    worker thread. All reads/writes include an ``owner_id`` filter; callers
    cannot accidentally query across tenants.
    """

    def __init__(self, client: Any, collection_name: str) -> None:
        self._client = client
        self.collection_name = collection_name
        self._collection: Any = None
        self._collection_lock = asyncio.Lock()

    async def _get_collection(self) -> Any:
        if self._collection is not None:
            return self._collection
        async with self._collection_lock:
            if self._collection is None:
                try:
                    self._collection = await run_in_threadpool(
                        self._client.get_or_create_collection,
                        name=self.collection_name,
                        configuration={"hnsw": {"space": "cosine"}},
                    )
                except Exception as exc:
                    logger.warning("Could not open Chroma collection", exc_info=True)
                    raise VectorStoreError() from exc
        return self._collection

    @staticmethod
    def _metadata(record: VectorRecord) -> dict[str, Any]:
        return {
            "owner_id": str(record.owner_id),
            "document_id": str(record.document_id),
            "chunk_index": record.chunk_index,
            "page_number": record.page_number,
            "filename": record.filename,
        }

    @staticmethod
    def _where(
        owner_id: uuid.UUID,
        document_ids: Sequence[uuid.UUID] | None = None,
    ) -> dict[str, Any]:
        clauses: list[dict[str, Any]] = [{"owner_id": str(owner_id)}]
        if document_ids is not None:
            clauses.append({"document_id": {"$in": [str(value) for value in document_ids]}})
        return clauses[0] if len(clauses) == 1 else {"$and": clauses}

    async def upsert(self, records: Sequence[VectorRecord]) -> None:
        if not records:
            return
        collection = await self._get_collection()
        for start in range(0, len(records), _READ_BATCH):
            batch = records[start : start + _READ_BATCH]
            try:
                await run_in_threadpool(
                    collection.upsert,
                    ids=[record.id for record in batch],
                    embeddings=[list(_validate_embedding(record.embedding)) for record in batch],
                    documents=[record.text for record in batch],
                    metadatas=[self._metadata(record) for record in batch],
                )
            except Exception as exc:
                logger.warning("Chroma upsert failed", exc_info=True)
                raise VectorStoreError() from exc

    async def delete_document(self, *, owner_id: uuid.UUID, document_id: uuid.UUID) -> None:
        collection = await self._get_collection()
        try:
            await run_in_threadpool(
                collection.delete,
                where=self._where(owner_id, [document_id]),
            )
        except Exception as exc:
            logger.warning("Chroma delete failed", exc_info=True)
            raise VectorStoreError() from exc

    async def query(
        self,
        *,
        owner_id: uuid.UUID,
        embedding: Sequence[float],
        top_k: int,
        min_score: float = 0.0,
        document_ids: Sequence[uuid.UUID] | None = None,
    ) -> list[VectorMatch]:
        if document_ids is not None and not document_ids:
            return []
        vector = list(_validate_embedding(embedding))
        collection = await self._get_collection()
        try:
            result = await run_in_threadpool(
                collection.query,
                query_embeddings=[vector],
                n_results=max(1, top_k),
                where=self._where(owner_id, document_ids),
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            logger.warning("Chroma query failed", exc_info=True)
            raise VectorStoreError() from exc

        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]

        matches: list[VectorMatch] = []
        for record_id, text, metadata, distance in zip(
            ids, documents, metadatas, distances, strict=False
        ):
            if not metadata or distance is None:
                continue
            score = max(0.0, min(1.0, 1.0 - float(distance)))
            if score < min_score:
                continue
            matches.append(
                VectorMatch(
                    id=str(record_id),
                    text=str(text or ""),
                    document_id=uuid.UUID(str(metadata["document_id"])),
                    chunk_index=int(metadata["chunk_index"]),
                    page_number=int(metadata["page_number"]),
                    filename=str(metadata["filename"]),
                    score=score,
                )
            )
        return matches

    async def count(
        self,
        *,
        owner_id: uuid.UUID,
        document_id: uuid.UUID | None = None,
    ) -> int:
        collection = await self._get_collection()
        try:
            result = await run_in_threadpool(
                collection.get,
                where=self._where(owner_id, [document_id] if document_id else None),
                include=["metadatas"],
            )
        except Exception as exc:
            logger.warning("Chroma count failed", exc_info=True)
            raise VectorStoreError() from exc
        return len(result.get("ids") or [])

    async def ping(self) -> None:
        try:
            await run_in_threadpool(self._client.heartbeat)
        except Exception as exc:
            logger.warning("Chroma heartbeat failed", exc_info=True)
            raise VectorStoreError() from exc


_VECTOR_STORE_CACHE: dict[tuple[str, str, int, bool, str], VectorStore] = {}


def _build_vector_store(
    backend: str,
    *,
    host: str,
    port: int,
    ssl: bool,
    collection_name: str,
) -> VectorStore:
    if backend == "memory":
        return MemoryVectorStore(collection_name)
    if backend == "chroma":
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - dependency is declared
            raise VectorStoreError("The Chroma client is not installed.") from exc
        try:
            client = chromadb.HttpClient(host=host, port=port, ssl=ssl)
        except Exception as exc:
            logger.warning("Could not create Chroma client", exc_info=True)
            raise VectorStoreError() from exc
        return ChromaVectorStore(client, collection_name)
    raise VectorStoreError("Unsupported vector store backend.")


def get_vector_store() -> VectorStore:
    """Return a cached store for the current settings."""
    settings = get_settings()
    key = (
        settings.vector_store_backend,
        settings.chroma_host,
        settings.chroma_port,
        settings.chroma_ssl,
        settings.vector_collection_name,
    )
    store = _VECTOR_STORE_CACHE.get(key)
    if store is None:
        store = _build_vector_store(
            settings.vector_store_backend,
            host=settings.chroma_host,
            port=settings.chroma_port,
            ssl=settings.chroma_ssl,
            collection_name=settings.vector_collection_name,
        )
        _VECTOR_STORE_CACHE[key] = store
    return store


def clear_memory_vectors() -> None:
    """Clear in-memory stores between tests without touching Chroma."""
    for store in _VECTOR_STORE_CACHE.values():
        if isinstance(store, MemoryVectorStore):
            store.clear()


def reset_vector_store_cache() -> None:
    """Drop cached stores (used by tests that change settings)."""
    _VECTOR_STORE_CACHE.clear()
