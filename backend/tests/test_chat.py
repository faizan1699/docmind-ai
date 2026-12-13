"""Phase 6 grounded chat streaming, citations and refusal tests."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pymupdf
from httpx import AsyncClient

from app.services.chat import REFUSAL_MESSAGE, _CitationFilter, _citations
from app.services.llm import Source

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

CREATE_MUTATION = """
mutation Create($title: String, $documentIds: [ID!]) {
  createConversation(title: $title, documentIds: $documentIds) {
    id
    title
  }
}
"""

DETAIL_QUERY = """
query Conversation($id: ID!) {
  conversation(conversationId: $id) {
    id
    title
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
    variables: dict[str, Any],
) -> dict[str, Any]:
    response = await client.post(
        GRAPHQL_URL,
        headers=headers,
        json={"query": query, "variables": variables},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _create_conversation(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    title: str | None = None,
    document_ids: list[str] | None = None,
) -> str:
    variables: dict[str, Any] = {}
    if title is not None:
        variables["title"] = title
    if document_ids is not None:
        variables["documentIds"] = document_ids
    body = await _graphql(client, headers, CREATE_MUTATION, variables)
    assert "errors" not in body, body
    return body["data"]["createConversation"]["id"]


def _parse_sse(body: str) -> list[tuple[str, Any]]:
    events: list[tuple[str, Any]] = []
    for block in body.strip().split("\n\n"):
        name = None
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data_lines.append(line[6:])
        if name is not None:
            payload = json.loads("\n".join(data_lines)) if data_lines else None
            events.append((name, payload))
    return events


async def test_chat_streams_grounded_answer_and_citations(client: AsyncClient) -> None:
    headers = await _authenticate(client, "chat@example.com")
    document_id = await _upload(
        client,
        headers,
        "The termination clause requires thirty days written notice before exit.",
        filename="contract.pdf",
    )
    conversation_id = await _create_conversation(
        client,
        headers,
        document_ids=[document_id],
    )
    question = "What does the termination clause require?"

    response = await client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": question},
    )

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _parse_sse(response.text)
    names = [name for name, _ in events]
    assert names[0] == "meta"
    assert "token" in names
    assert "citations" in names
    assert names[-1] == "done"

    meta = events[0][1]
    assert meta["conversation_id"] == conversation_id
    assert meta["title"] == question[:80]

    answer = "".join(payload["delta"] for name, payload in events if name == "token")
    assert "termination" in answer.lower()

    citations = next(payload for name, payload in events if name == "citations")
    assert len(citations) == 1
    citation = citations[0]
    assert citation["document_id"] == document_id
    assert citation["filename"] == "contract.pdf"
    assert citation["page"] == 1
    assert citation["chunk_id"] == f"{document_id}:0"
    assert "termination" in citation["excerpt"].lower()

    done = events[-1][1]
    assert done["message_id"]
    assert done["usage"]["total_tokens"] > 0

    detail = await _graphql(client, headers, DETAIL_QUERY, {"id": conversation_id})
    conversation = detail["data"]["conversation"]
    assert conversation["title"] == question[:80]
    assert [message["role"] for message in conversation["messages"]] == ["USER", "ASSISTANT"]
    assistant = conversation["messages"][1]
    assert assistant["modelName"] == "gpt-4o-mini"
    assert assistant["latencyMs"] is not None
    assert assistant["citations"][0]["chunkId"] == f"{document_id}:0"


async def test_chat_refuses_without_evidence(client: AsyncClient) -> None:
    headers = await _authenticate(client, "chat-empty@example.com")
    conversation_id = await _create_conversation(client, headers)

    response = await client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": "What is the capital of France?"},
    )

    assert response.status_code == 200, response.text
    events = _parse_sse(response.text)
    answer = "".join(payload["delta"] for name, payload in events if name == "token")
    assert answer == REFUSAL_MESSAGE
    citations = next(payload for name, payload in events if name == "citations")
    assert citations == []

    detail = await _graphql(client, headers, DETAIL_QUERY, {"id": conversation_id})
    assistant = detail["data"]["conversation"]["messages"][1]
    assert assistant["content"] == REFUSAL_MESSAGE
    assert assistant["citations"] == []


async def test_chat_respects_conversation_document_scope(client: AsyncClient) -> None:
    headers = await _authenticate(client, "chat-scope@example.com")
    alpha = await _upload(
        client,
        headers,
        "alpha apples grow in the northern orchard",
        filename="alpha.pdf",
    )
    beta = await _upload(
        client,
        headers,
        "beta bananas grow in the southern plantation",
        filename="beta.pdf",
    )
    conversation_id = await _create_conversation(
        client,
        headers,
        document_ids=[alpha],
    )

    response = await client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": "Where do beta bananas grow?"},
    )

    assert response.status_code == 200, response.text
    events = _parse_sse(response.text)
    citations = next(payload for name, payload in events if name == "citations")
    cited_documents = {citation["document_id"] for citation in citations}
    assert beta not in cited_documents
    assert cited_documents <= {alpha}


async def test_chat_rejects_another_users_conversation(client: AsyncClient) -> None:
    owner = await _authenticate(client, "chat-owner@example.com")
    conversation_id = await _create_conversation(client, owner)

    intruder = await _authenticate(client, "chat-intruder@example.com")
    response = await client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=intruder,
        json={"content": "Read this private conversation"},
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_chat_rejects_blank_content(client: AsyncClient) -> None:
    headers = await _authenticate(client, "chat-blank@example.com")
    conversation_id = await _create_conversation(client, headers)

    response = await client.post(
        f"/api/v1/chat/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": "   "},
    )

    assert response.status_code == 422


def test_citation_markers_are_validated_even_when_split() -> None:
    marker_filter = _CitationFilter(source_count=2)
    output = marker_filter.feed("First [S")
    output += marker_filter.feed("1], then [S")
    output += marker_filter.feed("9] and [S2].")
    output += marker_filter.flush()

    assert output == "First [S1], then  and [S2]."


def test_citations_only_include_valid_sources() -> None:
    source = Source(
        marker="S1",
        document_id=uuid.uuid4(),
        filename="contract.pdf",
        page_number=2,
        chunk_index=3,
        text="Thirty days written notice.",
    )

    citations = _citations("Termination needs notice [S1]. Invented [S7].", [source])

    assert len(citations) == 1
    assert citations[0]["document_id"] == str(source.document_id)
    assert citations[0]["chunk_id"] == f"{source.document_id}:3"
