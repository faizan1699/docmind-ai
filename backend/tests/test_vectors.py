"""Phase 4 embeddings, vector indexing and cleanup."""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from typing import Any

import pymupdf
import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document, DocumentChunk
from app.services import ingestion as ingestion_service
from app.services.embeddings import (
    DeterministicEmbeddingProvider,
    EmbeddingError,
    get_embedding_provider,
)
from app.services.ingestion import ingest_document
from app.services.vector_store import (
    ChromaVectorStore,
    MemoryVectorStore,
    VectorRecord,
    VectorStoreError,
    get_vector_store,
)

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

DELETE_MUTATION = """
mutation Delete($id: ID!) {
  deleteDocument(documentId: $id)
}
"""


def make_pdf(*page_texts: str) -> bytes:
    document = pymupdf.open()
    try:
        for text in page_texts:
            page = document.new_page()
            page.insert_textbox(pymupdf.Rect(72, 72, 523, 770), text, fontsize=11)
        return document.tobytes()
    finally:
        document.close()


async def _authenticate(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        REGISTER_URL,
        json={"email": email, "name": "Vector Owner", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _upload(
    client: AsyncClient,
    headers: dict[str, str],
    data: bytes,
    *,
    filename: str = "document.pdf",
) -> Response:
    return await client.post(
        UPLOAD_URL,
        headers=headers,
        files={"file": (filename, data, "application/pdf")},
    )


async def _delete_document(
    client: AsyncClient,
    headers: dict[str, str],
    document_id: str,
) -> dict[str, Any]:
    response = await client.post(
        GRAPHQL_URL,
        headers=headers,
        json={"query": DELETE_MUTATION, "variables": {"id": document_id}},
    )
    assert response.status_code == 200
    return response.json()


async def test_deterministic_embeddings_are_stable_and_normalised() -> None:
    provider = DeterministicEmbeddingProvider(256)

    first, second = await provider.embed_documents(
        ["contract termination notice", "contract termination notice"]
    )
    assert first == second
    assert len(first) == 256
    assert math.isclose(sum(value * value for value in first), 1.0, rel_tol=1e-9)

    related = await provider.embed_query("termination")
    unrelated = await provider.embed_query("banana smoothie")
    related_score = sum(a * b for a, b in zip(first, related, strict=True))
    unrelated_score = sum(a * b for a, b in zip(first, unrelated, strict=True))
    assert related_score > unrelated_score


async def test_memory_store_is_owner_and_document_scoped() -> None:
    owner = uuid.uuid4()
    other_owner = uuid.uuid4()
    first_document = uuid.uuid4()
    second_document = uuid.uuid4()
    provider = DeterministicEmbeddingProvider(128)
    vectors = await provider.embed_documents(
        ["contract termination notice", "banana smoothie recipe"]
    )

    records = [
        VectorRecord(
            id=f"{first_document}:0",
            embedding=tuple(vectors[0]),
            text="contract termination notice",
            owner_id=owner,
            document_id=first_document,
            chunk_index=0,
            page_number=1,
            filename="contract.pdf",
        ),
        VectorRecord(
            id=f"{second_document}:0",
            embedding=tuple(vectors[1]),
            text="banana smoothie recipe",
            owner_id=owner,
            document_id=second_document,
            chunk_index=0,
            page_number=1,
            filename="recipes.pdf",
        ),
        VectorRecord(
            id=f"{first_document}:0-other",
            embedding=tuple(vectors[0]),
            text="someone else's private contract",
            owner_id=other_owner,
            document_id=first_document,
            chunk_index=0,
            page_number=1,
            filename="private.pdf",
        ),
    ]

    store = MemoryVectorStore("test_chunks")
    await store.upsert(records)
    query = await provider.embed_query("termination")

    matches = await store.query(owner_id=owner, embedding=query, top_k=10)
    assert [match.document_id for match in matches] == [first_document, second_document]
    assert matches[0].text == "contract termination notice"

    only_second = await store.query(
        owner_id=owner,
        embedding=query,
        top_k=10,
        document_ids=[second_document],
    )
    assert {match.document_id for match in only_second} == {second_document}

    await store.delete_document(owner_id=owner, document_id=first_document)
    assert await store.count(owner_id=owner, document_id=first_document) == 0
    assert await store.count(owner_id=other_owner, document_id=first_document) == 1


async def test_ingestion_indexes_vectors_and_reingestion_replaces_them(
    client: AsyncClient,
    session: AsyncSession,
) -> None:
    headers = await _authenticate(client, "indexed@example.com")
    uploaded = await _upload(client, headers, make_pdf("contract termination notice"))
    assert uploaded.status_code == 201, uploaded.text
    body = uploaded.json()
    document_id = uuid.UUID(body["id"])

    document = await session.get(Document, document_id)
    assert document is not None
    assert document.status == "indexed"
    assert document.vector_collection == "docmind_chunks"
    assert document.doc_metadata["embedding_provider"] == "deterministic"

    chunk = await session.scalar(
        select(DocumentChunk).where(DocumentChunk.document_id == document_id)
    )
    assert chunk is not None
    assert chunk.vector_id == f"{document_id}:0"

    store = get_vector_store()
    assert isinstance(store, MemoryVectorStore)
    assert await store.count(owner_id=document.owner_id, document_id=document_id) == 1

    query = await get_embedding_provider().embed_query("contract termination")
    matches = await store.query(owner_id=document.owner_id, embedding=query, top_k=5)
    assert len(matches) == 1
    assert matches[0].document_id == document_id
    assert matches[0].page_number == 1
    assert matches[0].filename == "document.pdf"
    assert matches[0].score > 0.0

    await ingest_document(document_id)
    assert await store.count(owner_id=document.owner_id, document_id=document_id) == 1


async def test_delete_document_removes_vectors(
    client: AsyncClient,
    session: AsyncSession,
) -> None:
    headers = await _authenticate(client, "vector-delete@example.com")
    uploaded = await _upload(client, headers, make_pdf("delete my vectors"))
    document_id = uuid.UUID(uploaded.json()["id"])

    document = await session.get(Document, document_id)
    assert document is not None
    owner_id = document.owner_id
    store = get_vector_store()
    assert await store.count(owner_id=owner_id, document_id=document_id) == 1

    deleted = await _delete_document(client, headers, str(document_id))
    assert deleted["data"]["deleteDocument"] is True

    assert await store.count(owner_id=owner_id, document_id=document_id) == 0


async def test_vector_store_failure_marks_document_failed(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unavailable() -> None:
        raise VectorStoreError()

    monkeypatch.setattr(ingestion_service, "get_vector_store", unavailable)
    headers = await _authenticate(client, "vector-failure@example.com")

    response = await _upload(client, headers, make_pdf("will fail to index"))

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_message"] == "Vector indexing failed."

    document = await session.get(Document, uuid.UUID(body["id"]))
    assert document is not None
    assert document.doc_metadata["ingestion_error_code"] == "vector_index_failed"
    chunks = await session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
    )
    assert chunks == 0


async def test_embedding_failure_marks_document_failed(
    client: AsyncClient,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unavailable(_: Sequence[str]) -> list[list[float]]:
        raise EmbeddingError("provider down")

    monkeypatch.setattr(ingestion_service, "embed_texts", unavailable)
    headers = await _authenticate(client, "embedding-failure@example.com")

    response = await _upload(client, headers, make_pdf("will fail to embed"))

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "failed"
    assert body["error_message"] == "Embedding generation failed."

    document = await session.get(Document, uuid.UUID(body["id"]))
    assert document is not None
    assert document.doc_metadata["ingestion_error_code"] == "embedding_failed"


class _FakeCollection:
    def __init__(self) -> None:
        self.upserts: dict[str, dict[str, Any]] = {}
        self.deleted: list[dict[str, Any]] = []
        self.queries: list[dict[str, Any]] = []
        self.query_result: dict[str, Any] = {
            "ids": [],
            "documents": [],
            "metadatas": [],
            "distances": [],
        }

    def upsert(
        self,
        *,
        ids: list[str],
        embeddings: list[list[float]],
        documents: list[str],
        metadatas: list[dict[str, Any]],
    ) -> None:
        for record_id, embedding, text, metadata in zip(
            ids, embeddings, documents, metadatas, strict=True
        ):
            self.upserts[record_id] = {
                "embedding": embedding,
                "text": text,
                "metadata": metadata,
            }

    def delete(self, *, where: dict[str, Any]) -> None:
        self.deleted.append(where)

    def query(self, **kwargs: Any) -> dict[str, Any]:
        self.queries.append(kwargs)
        return self.query_result

    def get(self, *, where: dict[str, Any], include: list[str]) -> dict[str, Any]:
        _ = where, include
        return {"ids": list(self.upserts)}


class _FakeChromaClient:
    def __init__(self) -> None:
        self.collection = _FakeCollection()
        self.collection_name: str | None = None
        self.heartbeats = 0

    def get_or_create_collection(
        self, *, name: str, configuration: dict[str, Any]
    ) -> _FakeCollection:
        assert configuration == {"hnsw": {"space": "cosine"}}
        self.collection_name = name
        return self.collection

    def heartbeat(self) -> int:
        self.heartbeats += 1
        return self.heartbeats


async def test_chroma_adapter_maps_filters_and_scores() -> None:
    client = _FakeChromaClient()
    store = ChromaVectorStore(client, "test_chunks")
    owner_id = uuid.uuid4()
    document_id = uuid.uuid4()
    record = VectorRecord(
        id=f"{document_id}:0",
        embedding=(1.0, 0.0, 0.0),
        text="chunk text",
        owner_id=owner_id,
        document_id=document_id,
        chunk_index=0,
        page_number=3,
        filename="notes.pdf",
    )

    await store.upsert([record])
    assert client.collection_name == "test_chunks"
    assert client.collection.upserts[record.id]["metadata"] == {
        "owner_id": str(owner_id),
        "document_id": str(document_id),
        "chunk_index": 0,
        "page_number": 3,
        "filename": "notes.pdf",
    }

    client.collection.query_result = {
        "ids": [[record.id]],
        "documents": [[record.text]],
        "metadatas": [[client.collection.upserts[record.id]["metadata"]]],
        "distances": [[0.25]],
    }
    matches = await store.query(
        owner_id=owner_id,
        embedding=(1.0, 0.0, 0.0),
        top_k=3,
        min_score=0.5,
    )
    assert len(matches) == 1
    assert matches[0].score == pytest.approx(0.75)
    assert client.collection.queries[0]["where"] == {"owner_id": str(owner_id)}

    await store.delete_document(owner_id=owner_id, document_id=document_id)
    assert client.collection.deleted == [
        {
            "$and": [
                {"owner_id": str(owner_id)},
                {"document_id": {"$in": [str(document_id)]}},
            ]
        }
    ]

    await store.ping()
    assert client.heartbeats == 1
    assert await store.count(owner_id=owner_id, document_id=document_id) == 1
