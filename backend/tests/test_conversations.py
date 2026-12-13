"""Phase 6 conversation lifecycle and ownership tests."""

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
query Conversations($page: Int, $pageSize: Int) {
  conversations(page: $page, pageSize: $pageSize) {
    total
    page
    pageSize
    pages
    hasNext
    items { id title documentIds lastMessageAt }
  }
}
"""

DETAIL_QUERY = """
query Conversation($id: ID!) {
  conversation(conversationId: $id) {
    id
    title
    documentIds
    createdAt
    updatedAt
    messages {
      id
      role
      content
      modelName
      latencyMs
      citations { documentId filename page chunkIndex chunkId excerpt }
    }
  }
}
"""

CREATE_MUTATION = """
mutation Create($title: String, $documentIds: [ID!]) {
  createConversation(title: $title, documentIds: $documentIds) {
    id
    title
    documentIds
  }
}
"""

RENAME_MUTATION = """
mutation Rename($id: ID!, $title: String!) {
  renameConversation(conversationId: $id, title: $title) { id title }
}
"""

DELETE_MUTATION = """
mutation Delete($id: ID!) {
  deleteConversation(conversationId: $id)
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
        json={"email": email, "name": "Chat User", "password": PASSWORD},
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
    title: str | None = None,
    document_ids: list[str] | None = None,
) -> dict[str, Any]:
    variables: dict[str, Any] = {}
    if title is not None:
        variables["title"] = title
    if document_ids is not None:
        variables["documentIds"] = document_ids
    body = await _graphql(client, headers, CREATE_MUTATION, variables)
    assert "errors" not in body, body
    return body["data"]["createConversation"]


async def test_conversation_lifecycle(client: AsyncClient) -> None:
    headers = await _authenticate(client, "conversations@example.com")
    document_id = await _upload(client, headers, "project alpha notes", filename="alpha.pdf")

    created = await _create(
        client,
        headers,
        title="Alpha discussion",
        document_ids=[document_id],
    )
    conversation_id = created["id"]
    assert created["title"] == "Alpha discussion"
    assert created["documentIds"] == [document_id]

    listed = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 20})
    page = listed["data"]["conversations"]
    assert page["total"] == 1
    assert page["items"][0]["id"] == conversation_id

    detail = await _graphql(client, headers, DETAIL_QUERY, {"id": conversation_id})
    conversation = detail["data"]["conversation"]
    assert conversation["id"] == conversation_id
    assert conversation["messages"] == []
    assert conversation["documentIds"] == [document_id]

    renamed = await _graphql(
        client,
        headers,
        RENAME_MUTATION,
        {"id": conversation_id, "title": "Renamed alpha"},
    )
    assert renamed["data"]["renameConversation"]["title"] == "Renamed alpha"

    deleted = await _graphql(client, headers, DELETE_MUTATION, {"id": conversation_id})
    assert deleted["data"]["deleteConversation"] is True

    empty = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 20})
    assert empty["data"]["conversations"]["total"] == 0

    missing = await _graphql(client, headers, DETAIL_QUERY, {"id": conversation_id})
    assert missing["errors"][0]["extensions"]["code"] == "not_found"


async def test_conversation_list_is_paginated(client: AsyncClient) -> None:
    headers = await _authenticate(client, "conversation-pages@example.com")
    for index in range(3):
        await _create(client, headers, title=f"Conversation {index}")

    first = await _graphql(client, headers, LIST_QUERY, {"page": 1, "pageSize": 2})
    page = first["data"]["conversations"]
    assert page["total"] == 3
    assert page["pages"] == 2
    assert page["hasNext"] is True
    assert len(page["items"]) == 2

    second = await _graphql(client, headers, LIST_QUERY, {"page": 2, "pageSize": 2})
    assert second["data"]["conversations"]["hasNext"] is False
    assert len(second["data"]["conversations"]["items"]) == 1


async def test_conversation_scope_rejects_non_indexed_documents(
    client: AsyncClient,
    session: AsyncSession,
) -> None:
    headers = await _authenticate(client, "conversation-status@example.com")
    document_id = await _upload(client, headers, "temporary content", filename="temp.pdf")
    document = await session.get(Document, uuid.UUID(document_id))
    assert document is not None
    document.status = DocumentStatus.FAILED
    await session.commit()

    body = await _graphql(
        client,
        headers,
        CREATE_MUTATION,
        {"documentIds": [document_id]},
    )

    assert body["errors"][0]["extensions"]["code"] == "bad_request"
    assert "indexed" in body["errors"][0]["message"].lower()


async def test_conversation_scope_rejects_another_users_document(client: AsyncClient) -> None:
    owner = await _authenticate(client, "conversation-owner@example.com")
    document_id = await _upload(client, owner, "private notes", filename="private.pdf")

    intruder = await _authenticate(client, "conversation-intruder@example.com")
    body = await _graphql(
        client,
        intruder,
        CREATE_MUTATION,
        {"documentIds": [document_id]},
    )

    assert body["errors"][0]["extensions"]["code"] == "not_found"


async def test_conversations_are_owner_scoped(client: AsyncClient) -> None:
    owner = await _authenticate(client, "conversation-a@example.com")
    created = await _create(client, owner, title="Private plan")
    conversation_id = created["id"]

    intruder = await _authenticate(client, "conversation-b@example.com")
    detail = await _graphql(client, intruder, DETAIL_QUERY, {"id": conversation_id})
    rename = await _graphql(
        client,
        intruder,
        RENAME_MUTATION,
        {"id": conversation_id, "title": "Hijacked"},
    )
    delete = await _graphql(client, intruder, DELETE_MUTATION, {"id": conversation_id})

    assert detail["errors"][0]["extensions"]["code"] == "not_found"
    assert rename["errors"][0]["extensions"]["code"] == "not_found"
    assert delete["errors"][0]["extensions"]["code"] == "not_found"

    listed = await _graphql(client, intruder, LIST_QUERY, {"page": 1, "pageSize": 20})
    assert listed["data"]["conversations"]["total"] == 0
