"""Phase 7 grounded AI tool tests."""

from __future__ import annotations

from typing import Any

import pymupdf
from httpx import AsyncClient

REGISTER_URL = "/api/v1/auth/register"
UPLOAD_URL = "/api/v1/documents/upload"
GRAPHQL_URL = "/graphql"
PASSWORD = "S3cure-passphrase!"

TOOL_FIELDS = """
    tool
    title
    overview
    items {
      title
      content
      options
      answer
      explanation
      citations { documentId filename page chunkIndex chunkId excerpt }
    }
    citations { documentId filename page chunkIndex chunkId excerpt }
"""


def _mutation(name: str) -> str:
    return f"""
mutation Run($input: ToolInput!) {{
  {name}(input: $input) {{
    {TOOL_FIELDS}
  }}
}}
"""


SUMMARY_MUTATION = _mutation("summarize")
COMPARE_MUTATION = _mutation("compareDocuments")
EXTRACT_MUTATION = _mutation("extractKeyInformation")
FLASHCARDS_MUTATION = _mutation("generateFlashcards")
QUIZ_MUTATION = _mutation("generateQuiz")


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
        json={"email": email, "name": "Tool User", "password": PASSWORD},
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


async def _run(
    client: AsyncClient,
    headers: dict[str, str],
    mutation: str,
    document_ids: list[str],
    *,
    max_items: int = 5,
) -> dict[str, Any]:
    response = await client.post(
        GRAPHQL_URL,
        headers=headers,
        json={
            "query": mutation,
            "variables": {"input": {"documentIds": document_ids, "maxItems": max_items}},
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_summary_returns_grounded_items(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-summary@example.com")
    document_id = await _upload(
        client,
        headers,
        "The service agreement requires thirty days written notice. "
        "Payment is due within fifteen days of invoice receipt.",
        filename="agreement.pdf",
    )

    body = await _run(client, headers, SUMMARY_MUTATION, [document_id])
    assert "errors" not in body, body
    result = body["data"]["summarize"]
    assert result["tool"] == "summary"
    assert result["title"] == "Document summary"
    assert result["items"]
    assert result["citations"]
    for item in result["items"]:
        assert item["citations"]
        assert item["citations"][0]["documentId"] == document_id
        assert "[S" in item["content"]


async def test_compare_documents_cites_both_documents(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-compare@example.com")
    first = await _upload(
        client,
        headers,
        "The service agreement requires thirty days written notice. "
        "Payment is due within fifteen days.",
        filename="alpha.pdf",
    )
    second = await _upload(
        client,
        headers,
        "The service agreement allows immediate termination. " "Payment is due on receipt.",
        filename="beta.pdf",
    )

    body = await _run(client, headers, COMPARE_MUTATION, [first, second])
    result = body["data"]["compareDocuments"]
    assert result["tool"] == "compare"
    assert len(result["items"]) >= 2
    cited_documents = {citation["documentId"] for citation in result["citations"]}
    assert {first, second} <= cited_documents


async def test_extract_key_information_is_grounded(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-extract@example.com")
    document_id = await _upload(
        client,
        headers,
        "The annual fee is twelve thousand dollars. The renewal date is March first.",
        filename="pricing.pdf",
    )

    body = await _run(client, headers, EXTRACT_MUTATION, [document_id])
    result = body["data"]["extractKeyInformation"]
    assert result["tool"] == "extract"
    assert result["items"]
    assert all(item["citations"] for item in result["items"])


async def test_flashcards_have_answers_and_citations(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-flashcards@example.com")
    document_id = await _upload(
        client,
        headers,
        "The agreement requires written notice before termination. "
        "Confidential information must remain protected after expiry.",
        filename="terms.pdf",
    )

    body = await _run(client, headers, FLASHCARDS_MUTATION, [document_id])
    result = body["data"]["generateFlashcards"]
    assert result["tool"] == "flashcards"
    assert result["items"]
    for item in result["items"]:
        assert "Fill in the blank" in item["title"]
        assert item["answer"]
        assert item["explanation"]
        assert item["citations"]


async def test_quiz_has_options_and_a_valid_answer(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-quiz@example.com")
    document_id = await _upload(
        client,
        headers,
        "The agreement requires written notice before termination. "
        "Payment is due within fifteen days. Confidential information must remain protected.",
        filename="quiz.pdf",
    )

    body = await _run(client, headers, QUIZ_MUTATION, [document_id])
    result = body["data"]["generateQuiz"]
    assert result["tool"] == "quiz"
    assert result["items"]
    for item in result["items"]:
        assert len(item["options"]) >= 3
        assert item["answer"] in item["options"]
        assert item["explanation"]
        assert item["citations"]


async def test_compare_requires_two_documents(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-single@example.com")
    document_id = await _upload(client, headers, "A single agreement document.")

    body = await _run(client, headers, COMPARE_MUTATION, [document_id])

    assert body["errors"][0]["extensions"]["code"] == "bad_request"


async def test_tool_rejects_another_users_document(client: AsyncClient) -> None:
    owner = await _authenticate(client, "tools-owner@example.com")
    document_id = await _upload(client, owner, "Private agreement details.")

    intruder = await _authenticate(client, "tools-intruder@example.com")
    body = await _run(client, intruder, SUMMARY_MUTATION, [document_id])

    assert body["errors"][0]["extensions"]["code"] == "not_found"


async def test_tool_rejects_empty_scope(client: AsyncClient) -> None:
    headers = await _authenticate(client, "tools-empty@example.com")

    body = await _run(client, headers, SUMMARY_MUTATION, [])

    assert body["errors"][0]["extensions"]["code"] == "bad_request"


async def test_tool_requires_authentication(client: AsyncClient) -> None:
    body = await _run(client, {}, SUMMARY_MUTATION, ["00000000-0000-0000-0000-000000000000"])

    assert body["errors"][0]["extensions"]["code"] == "unauthorized"
