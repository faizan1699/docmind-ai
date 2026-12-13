"""Phase 5 hybrid search: ranking, filters and tenant isolation."""

from __future__ import annotations

import uuid
from typing import Any

import pymupdf
from httpx import AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document
from app.models.document import DocumentStatus
from app.services import search as search_service
from app.services.embeddings import EmbeddingError
from app.services.vector_store import VectorStoreError

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

SEARCH_QUERY = """
query Search($input: SearchInput!) {
  search(input: $input) {
    total
    page
    pageSize
    pages
    hasNext
    items {
      documentId
      filename
      pageNumber
      chunkIndex
      snippet
      score
      matchType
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
        json={"email": email, "name": "Search User", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _upload(
    client: AsyncClient,
    headers: dict[str, str],
    text: str,
    *,
    filename: str = "document.pdf",
) -> Response:
    return await client.post(
        UPLOAD_URL,
        headers=headers,
        files={"file": (filename, make_pdf(text), "application/pdf")},
    )


async def _graphql(
    client: AsyncClient,
    headers: dict[str, str],
    query: str,
    variables: dict[str, Any],
) -> dict[str, Any]:
    response = await client.post(
        GRAPHQL_URL,
        headers=headers,
        json={"query": query, "variables": variables},
    )
    assert response.status_code == 200
    return response.json()


async def _search(
    client: AsyncClient,
    headers: dict[str, str],
    query: str,
    *,
    document_ids: list[str] | None = None,
    page: int = 1,
    page_size: int = 10,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "query": query,
        "page": page,
        "pageSize": page_size,
    }
    if document_ids is not None:
        payload["documentIds"] = document_ids
    return await _graphql(client, headers, SEARCH_QUERY, {"input": payload})


async def test_search_requires_authentication(client: AsyncClient) -> None:
    body = await _search(client, {}, "contract")

    assert body["data"] is None
    assert body["errors"][0]["extensions"]["code"] == "unauthorized"


async def test_hybrid_search_returns_citation_ready_hits(client: AsyncClient) -> None:
    headers = await _authenticate(client, "search@example.com")
    uploaded = await _upload(
        client,
        headers,
        "contract termination requires thirty days written notice",
        filename="contract.pdf",
    )
    await _upload(
        client,
        headers,
        "banana smoothie recipe with yogurt and honey",
        filename="recipes.pdf",
    )

    body = await _search(client, headers, "contract termination")
    assert "errors" not in body, body
    results = body["data"]["search"]
    assert results["total"] == 1
    hit = results["items"][0]
    assert hit["documentId"] == uploaded.json()["id"]
    assert hit["filename"] == "contract.pdf"
    assert hit["pageNumber"] == 1
    assert "contract" in hit["snippet"].lower()
    assert hit["score"] > 0.0
    assert hit["matchType"] == "HYBRID"


async def test_search_uses_current_filename_after_rename(client: AsyncClient) -> None:
    headers = await _authenticate(client, "search-rename@example.com")
    uploaded = await _upload(
        client,
        headers,
        "termination notice obligations",
        filename="before.pdf",
    )
    document_id = uploaded.json()["id"]

    renamed = await _graphql(
        client,
        headers,
        RENAME_MUTATION,
        {"id": document_id, "name": "after.pdf"},
    )
    assert renamed["data"]["renameDocument"]["filename"] == "after.pdf"

    body = await _search(client, headers, "termination notice")
    hit = body["data"]["search"]["items"][0]
    assert hit["filename"] == "after.pdf"


async def test_search_is_owner_scoped(client: AsyncClient) -> None:
    owner = await _authenticate(client, "search-owner@example.com")
    await _upload(client, owner, "private contract termination", filename="private.pdf")

    intruder = await _authenticate(client, "search-intruder@example.com")
    body = await _search(client, intruder, "contract termination")

    assert body["data"]["search"]["total"] == 0
    assert body["data"]["search"]["items"] == []


async def test_search_can_be_scoped_to_documents(client: AsyncClient) -> None:
    headers = await _authenticate(client, "search-filter@example.com")
    first = await _upload(
        client,
        headers,
        "contract alpha payment terms",
        filename="alpha.pdf",
    )
    second = await _upload(
        client,
        headers,
        "contract beta payment terms",
        filename="beta.pdf",
    )

    body = await _search(
        client,
        headers,
        "contract payment",
        document_ids=[first.json()["id"]],
    )
    results = body["data"]["search"]
    assert results["total"] == 1
    assert results["items"][0]["documentId"] == first.json()["id"]
    assert results["items"][0]["documentId"] != second.json()["id"]


async def test_search_falls_back_to_keyword_when_embeddings_fail(
    client: AsyncClient,
    monkeypatch,
) -> None:
    async def unavailable(_: str) -> list[float]:
        raise EmbeddingError("provider down")

    monkeypatch.setattr(search_service, "embed_query", unavailable)
    headers = await _authenticate(client, "search-keyword@example.com")
    await _upload(client, headers, "keyword fallback contract", filename="contract.pdf")

    body = await _search(client, headers, "keyword fallback")

    results = body["data"]["search"]
    assert results["total"] == 1
    assert results["items"][0]["matchType"] == "KEYWORD"


async def test_search_falls_back_to_keyword_when_index_is_unavailable(
    client: AsyncClient,
    monkeypatch,
) -> None:
    def unavailable() -> None:
        raise VectorStoreError()

    monkeypatch.setattr(search_service, "get_vector_store", unavailable)
    headers = await _authenticate(client, "search-index@example.com")
    await _upload(client, headers, "index outage contract", filename="contract.pdf")

    body = await _search(client, headers, "index outage")

    results = body["data"]["search"]
    assert results["total"] == 1
    assert results["items"][0]["matchType"] == "KEYWORD"


async def test_search_excludes_documents_that_are_no_longer_indexed(
    client: AsyncClient,
    session: AsyncSession,
) -> None:
    headers = await _authenticate(client, "search-status@example.com")
    uploaded = await _upload(client, headers, "stale indexed content", filename="stale.pdf")
    document = await session.get(Document, uuid.UUID(uploaded.json()["id"]))
    assert document is not None

    indexed = await _search(client, headers, "stale indexed")
    assert indexed["data"]["search"]["total"] == 1

    document.status = DocumentStatus.FAILED
    await session.commit()

    body = await _search(client, headers, "stale indexed")
    assert body["data"]["search"]["total"] == 0


async def test_search_is_paginated(client: AsyncClient) -> None:
    headers = await _authenticate(client, "search-pages@example.com")
    for index in range(3):
        response = await _upload(
            client,
            headers,
            f"shared pagination keyword document {index}",
            filename=f"page-{index}.pdf",
        )
        assert response.status_code == 201

    first_page = await _search(client, headers, "shared pagination", page=1, page_size=2)
    results = first_page["data"]["search"]
    assert results["total"] == 3
    assert results["pages"] == 2
    assert results["hasNext"] is True
    assert len(results["items"]) == 2

    second_page = await _search(client, headers, "shared pagination", page=2, page_size=2)
    assert second_page["data"]["search"]["hasNext"] is False
    assert len(second_page["data"]["search"]["items"]) == 1


async def test_empty_search_query_is_rejected(client: AsyncClient) -> None:
    headers = await _authenticate(client, "search-empty@example.com")

    body = await _search(client, headers, "   ")

    assert body["data"] is None
    assert body["errors"][0]["extensions"]["code"] == "bad_request"
