"""Phase 3 document upload, ingestion and GraphQL library behaviour."""

from __future__ import annotations

import uuid
from typing import Any

import pymupdf
import pytest
from httpx import AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import Document, DocumentChunk, DocumentStatus
from app.services.extraction import chunk_pages
from app.services.ingestion import ingest_document
from app.services.storage import document_storage_path, sanitize_filename

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

DOCUMENTS_QUERY = """
query Documents($page: Int!, $pageSize: Int!, $search: String, $status: DocumentStatus) {
  documents(page: $page, pageSize: $pageSize, search: $search, status: $status) {
    total
    page
    pageSize
    pages
    hasNext
    items {
      id
      filename
      status
      pageCount
    }
  }
}
"""

RENAME_MUTATION = """
mutation Rename($id: ID!, $name: String!) {
  renameDocument(documentId: $id, filename: $name) {
    id
    filename
  }
}
"""

DELETE_MUTATION = """
mutation Delete($id: ID!) {
  deleteDocument(documentId: $id)
}
"""


def make_pdf(*page_texts: str) -> bytes:
    """Build a small in-memory PDF with one page per string."""
    document = pymupdf.open()
    try:
        if not page_texts:
            document.new_page()
        for text in page_texts:
            page = document.new_page()
            if text:
                page.insert_textbox(pymupdf.Rect(72, 72, 523, 770), text, fontsize=11)
        return document.tobytes()
    finally:
        document.close()


async def _authenticate(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        REGISTER_URL,
        json={"email": email, "name": "Test Owner", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _upload(
    client: AsyncClient,
    headers: dict[str, str],
    data: bytes,
    *,
    filename: str = "document.pdf",
    content_type: str = "application/pdf",
) -> Response:
    return await client.post(
        UPLOAD_URL,
        headers=headers,
        files={"file": (filename, data, content_type)},
    )


async def _graphql(
    client: AsyncClient,
    headers: dict[str, str],
    query: str,
    variables: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = await client.post(
        GRAPHQL_URL,
        headers=headers,
        json={"query": query, "variables": variables or {}},
    )
    assert response.status_code == 200
    return response.json()


async def test_upload_requires_authentication(client: AsyncClient) -> None:
    response = await _upload(client, {}, make_pdf("hello"))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_upload_extracts_chunks_and_indexes_document(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await _authenticate(client, "owner@example.com")
    pdf = make_pdf("Alpha page text about contracts.", "Beta page text about notices.")

    response = await _upload(client, headers, pdf, filename="notes.pdf")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "indexed"
    assert body["page_count"] == 2
    assert body["filename"] == "notes.pdf"
    assert body["error_message"] is None

    document_id = uuid.UUID(body["id"])
    document = await session.get(Document, document_id)
    assert document is not None
    assert document.checksum
    assert document.file_size == len(pdf)

    chunks = (
        await session.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        )
    ).all()
    assert len(chunks) == 2
    assert [chunk.page_number for chunk in chunks] == [1, 2]
    assert [chunk.chunk_index for chunk in chunks] == [0, 1]

    stored = document_storage_path(document.owner_id, document_id)
    assert stored.exists()
    assert stored.read_bytes() == pdf


async def test_upload_rejects_non_pdf_content(client: AsyncClient, session: AsyncSession) -> None:
    headers = await _authenticate(client, "mime@example.com")

    wrong_type = await _upload(
        client,
        headers,
        make_pdf("text"),
        content_type="text/plain",
    )
    assert wrong_type.status_code == 415

    fake_pdf = await _upload(client, headers, b"this is not a pdf")
    assert fake_pdf.status_code == 415
    assert fake_pdf.json()["error"]["code"] == "unsupported_media_type"

    total = await session.scalar(select(func.count()).select_from(Document))
    assert total == 0


async def test_upload_enforces_size_limit(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, session: AsyncSession
) -> None:
    headers = await _authenticate(client, "size@example.com")
    monkeypatch.setattr(get_settings(), "max_upload_mb", 0)

    response = await _upload(client, headers, make_pdf("too large"))

    assert response.status_code == 413
    total = await session.scalar(select(func.count()).select_from(Document))
    assert total == 0


async def test_scanned_pdf_without_text_is_marked_failed(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await _authenticate(client, "scanned@example.com")

    response = await _upload(client, headers, make_pdf(), filename="scan.pdf")

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "failed"
    assert "No extractable text" in body["error_message"]

    document = await session.get(Document, uuid.UUID(body["id"]))
    assert document is not None
    assert document.doc_metadata["ingestion_error_code"] == "no_extractable_text"
    chunk_count = await session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document.id)
    )
    assert chunk_count == 0


async def test_status_endpoint_is_ownership_scoped(client: AsyncClient) -> None:
    owner = await _authenticate(client, "status-owner@example.com")
    uploaded = await _upload(client, owner, make_pdf("status text"))
    document_id = uploaded.json()["id"]

    other = await _authenticate(client, "status-other@example.com")
    forbidden = await client.get(f"/api/v1/documents/{document_id}/status", headers=other)
    assert forbidden.status_code == 404

    allowed = await client.get(f"/api/v1/documents/{document_id}/status", headers=owner)
    assert allowed.status_code == 200
    assert allowed.json()["status"] == "indexed"


async def test_document_file_and_page_are_owner_scoped(client: AsyncClient) -> None:
    owner = await _authenticate(client, "viewer-owner@example.com")
    pdf = make_pdf("Alpha page about contracts.", "Beta page about notices.")
    uploaded = await _upload(client, owner, pdf, filename="viewer.pdf")
    document_id = uploaded.json()["id"]

    file_response = await client.get(f"/api/v1/documents/{document_id}/file", headers=owner)
    assert file_response.status_code == 200
    assert file_response.headers["content-type"] == "application/pdf"
    assert "inline" in file_response.headers["content-disposition"]
    assert file_response.headers["x-content-type-options"] == "nosniff"
    assert file_response.content == pdf

    first_page = await client.get(f"/api/v1/documents/{document_id}/pages/1", headers=owner)
    assert first_page.status_code == 200
    page = first_page.json()
    assert page["document_id"] == document_id
    assert page["page_number"] == 1
    assert page["page_count"] == 2
    assert page["chunks"]
    assert "Alpha" in page["chunks"][0]["content"]

    second_page = await client.get(f"/api/v1/documents/{document_id}/pages/2", headers=owner)
    assert second_page.status_code == 200
    assert "Beta" in second_page.json()["chunks"][0]["content"]

    missing_page = await client.get(f"/api/v1/documents/{document_id}/pages/99", headers=owner)
    assert missing_page.status_code == 404

    intruder = await _authenticate(client, "viewer-intruder@example.com")
    assert (
        await client.get(f"/api/v1/documents/{document_id}/file", headers=intruder)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/documents/{document_id}/pages/1", headers=intruder)
    ).status_code == 404


async def test_graphql_documents_require_authentication(client: AsyncClient) -> None:
    body = await _graphql(
        client,
        {},
        DOCUMENTS_QUERY,
        {"page": 1, "pageSize": 10},
    )

    assert body["data"] is None
    assert body["errors"][0]["extensions"]["code"] == "unauthorized"


async def test_graphql_library_is_paginated_filtered_and_isolated(
    client: AsyncClient,
) -> None:
    owner = await _authenticate(client, "library@example.com")
    await _upload(client, owner, make_pdf("alpha"), filename="alpha.pdf")
    await _upload(client, owner, make_pdf("beta"), filename="beta.pdf")
    await _upload(client, owner, make_pdf(), filename="scan.pdf")

    first_page = await _graphql(
        client,
        owner,
        DOCUMENTS_QUERY,
        {"page": 1, "pageSize": 2},
    )
    page_data = first_page["data"]["documents"]
    assert page_data["total"] == 3
    assert page_data["pages"] == 2
    assert page_data["hasNext"] is True
    assert len(page_data["items"]) == 2

    search = await _graphql(
        client,
        owner,
        DOCUMENTS_QUERY,
        {"page": 1, "pageSize": 10, "search": "alpha"},
    )
    assert search["data"]["documents"]["total"] == 1
    assert search["data"]["documents"]["items"][0]["filename"] == "alpha.pdf"

    failed = await _graphql(
        client,
        owner,
        DOCUMENTS_QUERY,
        {"page": 1, "pageSize": 10, "status": "FAILED"},
    )
    assert failed["data"]["documents"]["total"] == 1
    assert failed["data"]["documents"]["items"][0]["filename"] == "scan.pdf"

    intruder = await _authenticate(client, "library-other@example.com")
    isolated = await _graphql(
        client,
        intruder,
        DOCUMENTS_QUERY,
        {"page": 1, "pageSize": 10},
    )
    assert isolated["data"]["documents"]["total"] == 0


async def test_graphql_rename_and_delete_document(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await _authenticate(client, "mutate@example.com")
    uploaded = await _upload(client, headers, make_pdf("mutable text"), filename="before.pdf")
    document_id = uploaded.json()["id"]

    renamed = await _graphql(
        client,
        headers,
        RENAME_MUTATION,
        {"id": document_id, "name": "after.pdf"},
    )
    assert "errors" not in renamed
    assert renamed["data"]["renameDocument"]["filename"] == "after.pdf"

    document = await session.get(Document, uuid.UUID(document_id))
    assert document is not None
    owner_id = document.owner_id

    deleted = await _graphql(client, headers, DELETE_MUTATION, {"id": document_id})
    assert deleted["data"]["deleteDocument"] is True

    session.expire_all()
    document = await session.get(Document, uuid.UUID(document_id))
    assert document is None
    chunks = await session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == uuid.UUID(document_id))
    )
    assert chunks == 0
    stored = document_storage_path(owner_id, uuid.UUID(document_id))
    assert not stored.exists()


async def test_graphql_cannot_touch_another_users_document(client: AsyncClient) -> None:
    owner = await _authenticate(client, "private@example.com")
    uploaded = await _upload(client, owner, make_pdf("private text"))
    document_id = uploaded.json()["id"]

    intruder = await _authenticate(client, "intruder@example.com")
    rename = await _graphql(
        client,
        intruder,
        RENAME_MUTATION,
        {"id": document_id, "name": "stolen.pdf"},
    )
    assert rename["errors"][0]["extensions"]["code"] == "not_found"

    delete = await _graphql(client, intruder, DELETE_MUTATION, {"id": document_id})
    assert delete["errors"][0]["extensions"]["code"] == "not_found"

    still_there = await client.get(f"/api/v1/documents/{document_id}/status", headers=owner)
    assert still_there.status_code == 200


async def test_reingestion_replaces_chunks_instead_of_duplicating(
    client: AsyncClient, session: AsyncSession
) -> None:
    headers = await _authenticate(client, "retry@example.com")
    uploaded = await _upload(client, headers, make_pdf("retry text"))
    document_id = uuid.UUID(uploaded.json()["id"])

    await ingest_document(document_id)

    chunk_count = await session.scalar(
        select(func.count())
        .select_from(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
    )
    assert chunk_count == 1
    document = await session.get(Document, document_id)
    assert document is not None
    assert document.status is DocumentStatus.INDEXED


def test_chunking_preserves_page_numbers_and_overlap() -> None:
    long_text = "x" * 2000

    chunks = chunk_pages([long_text, ""], chunk_size=900, chunk_overlap=150)

    assert len(chunks) == 3
    assert [chunk.index for chunk in chunks] == [0, 1, 2]
    assert all(chunk.page_number == 1 for chunk in chunks)
    assert chunks[0].content[-150:] == chunks[1].content[:150]


def test_upload_filenames_are_sanitised() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd.pdf"
    assert sanitize_filename("C:\\Users\\me\\Report.PDF") == "Report.PDF"
    assert sanitize_filename("") == "document.pdf"
