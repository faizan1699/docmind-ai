"""Phase 7 collection CRUD, membership and ownership tests."""

from __future__ import annotations

import uuid
from typing import Any

import pymupdf
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Document
from app.models.document import DocumentStatus

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

LIST_QUERY = """
query Collections($page: Int, $pageSize: Int, $search: String) {
  collections(page: $page, pageSize: $pageSize, search: $search) {
    total
    page
    pageSize
    pages
    hasNext
    items { id name description documentIds documentCount }
  }
}
"""

CREATE_MUTATION = """
mutation Create($name: String!, $description: String, $documentIds: [ID!]) {
  createCollection(name: $name, description: $description, documentIds: $documentIds) {
    id
    name
    description
    documentIds
    documentCount
  }
}
"""

UPDATE_MUTATION = """
mutation Update($id: ID!, $name: String, $description: String, $documentIds: [ID!]) {
  updateCollection(
    collectionId: $id
    name: $name
    description: $description
    documentIds: $documentIds
  ) {
    id
    name
    description
    documentIds
    documentCount
  }
}
"""

DELETE_MUTATION = """
mutation Delete($id: ID!) {
  deleteCollection(collectionId: $id)
}
"""

DOCUMENTS_QUERY = """
query Documents { documents { total items { id } } }
"""


def make_pdf(text: str) -> bytes:
    document = pymupdf.open()
    try:
        page = document.new_page()
        page.insert_textbox(pymupdf.Rect(72, 72, 523, 770), text, fontsize=11)
        return document.tobytes()
    finally:
        document.close()


async def _authenticate(client: AsyncClient, email: str) -> dict[str, str]:
    response = await client.post(
        REGISTER_URL,
        json={"email": email, "name": "Collection User", "password": PASSWORD},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


async def _upload(
    client: AsyncClient,
    headers: dict[str, str],
    text: str,
    *,
    filename: str = "document.pdf",
) -> str:
    response = await client.post(
        UPLOAD_URL,
        headers=headers,
        files={"file": (filename, make_pdf(text), "application/pdf")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["status"] == "indexed"
    return response.json()["id"]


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
    assert response.status_code == 200, response.text
    return response.json()


async def _create(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    name: str,
    description: str | None = None,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    variables: dict[str, Any] = {"name": name}
    if description is not None:
        variables["description"] = description
    if document_ids is not None:
        variables["documentIds"] = document_ids
    body = await _graphql(client, headers, CREATE_MUTATION, variables)
    assert "errors" not in body, body
    return body["data"]["createCollection"]


async def test_collection_lifecycle_and_membership(client: AsyncClient) -> None:
    headers = await _authenticate(client, "collections@example.com")
    first = await _upload(client, headers, "alpha project notes", filename="alpha.pdf")
    second = await _upload(client, headers, "beta project notes", filename="beta.pdf")

    created = await _create(
        client,
        headers,
        name="Project Alpha",
        description="Working set",
        document_ids=[first, second],
    )
    collection_id = created["id"]
    assert created["name"] == "Project Alpha"
    assert created["description"] == "Working set"
    assert created["documentIds"] == sorted([first, second])
    assert created["documentCount"] == 2

    listed = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 20})
    page = listed["data"]["collections"]
    assert page["total"] == 1
    assert page["items"][0]["id"] == collection_id

    searched = await _graphql(
        client,
        headers,
        LIST_QUERY,
        {"page": 1, "pageSize": 20, "search": "working"},
    )
    assert searched["data"]["collections"]["total"] == 1

    updated = await _graphql(
        client,
        headers,
        UPDATE_MUTATION,
        {
            "id": collection_id,
            "name": "Project Alpha Revised",
            "description": "Narrowed scope",
            "documentIds": [first],
        },
    )
    changed = updated["data"]["updateCollection"]
    assert changed["name"] == "Project Alpha Revised"
    assert changed["description"] == "Narrowed scope"
    assert changed["documentIds"] == [first]
    assert changed["documentCount"] == 1

    deleted = await _graphql(client, headers, DELETE_MUTATION, {"id": collection_id})
    assert deleted["data"]["deleteCollection"] is True

    empty = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 20})
    assert empty["data"]["collections"]["total"] == 0

    documents = await _graphql(client, headers, DOCUMENTS_QUERY)
    assert documents["data"]["documents"]["total"] == 2


async def test_collection_names_are_unique_per_owner(client: AsyncClient) -> None:
    headers = await _authenticate(client, "collection-unique@example.com")
    await _create(client, headers, name="Contracts")

    duplicate = await _graphql(client, headers, CREATE_MUTATION, {"name": "Contracts"})
    assert duplicate["errors"][0]["extensions"]["code"] == "conflict"

    other = await _create(client, headers, name="Research")
    renamed = await _graphql(
        client,
        headers,
        UPDATE_MUTATION,
        {"id": other["id"], "name": "Contracts"},
    )
    assert renamed["errors"][0]["extensions"]["code"] == "conflict"


async def test_collection_rejects_non_indexed_documents(
    client: AsyncClient,
    session: AsyncSession,
) -> None:
    headers = await _authenticate(client, "collection-status@example.com")
    document_id = await _upload(client, headers, "temporary notes", filename="temp.pdf")
    document = await session.get(Document, uuid.UUID(document_id))
    assert document is not None
    document.status = DocumentStatus.FAILED
    await session.commit()

    body = await _graphql(
        client,
        headers,
        CREATE_MUTATION,
        {"name": "Broken scope", "documentIds": [document_id]},
    )

    assert body["errors"][0]["extensions"]["code"] == "bad_request"


async def test_collections_are_owner_scoped(client: AsyncClient) -> None:
    owner = await _authenticate(client, "collection-owner@example.com")
    created = await _create(client, owner, name="Private collection")
    collection_id = created["id"]

    intruder = await _authenticate(client, "collection-intruder@example.com")
    listed = await _graphql(client, intruder, LIST_QUERY, {"page": 1, "pageSize": 20})
    updated = await _graphql(
        client,
        intruder,
        UPDATE_MUTATION,
        {"id": collection_id, "name": "Hijacked"},
    )
    deleted = await _graphql(client, intruder, DELETE_MUTATION, {"id": collection_id})

    assert listed["data"]["collections"]["total"] == 0
    assert updated["errors"][0]["extensions"]["code"] == "not_found"
    assert deleted["errors"][0]["extensions"]["code"] == "not_found"


async def test_collection_list_is_paginated(client: AsyncClient) -> None:
    headers = await _authenticate(client, "collection-pages@example.com")
    for index in range(3):
        await _create(client, headers, name=f"Collection {index}")

    first = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 2})
    page = first["data"]["collections"]
    assert page["total"] == 3
    assert page["pages"] == 2
    assert page["hasNext"] is True
    assert len(page["items"]) == 2

    second = await _graphql(client, headers, LIST_QUERY, {"page": 2, "pageSize": 2})
    assert second["data"]["collections"]["hasNext"] is False
    assert len(second["data"]["collections"]["items"]) == 1
