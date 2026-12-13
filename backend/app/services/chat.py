"""Grounded chat: retrieval, prompt assembly, streaming and citation validation."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.models.conversation import Conversation
from app.models.message import MessageRole
from app.services import conversations as conversation_service
from app.services import search as search_service
from app.services.llm import (
    ChatTurn,
    LLMError,
    RagPrompt,
    Source,
    get_llm_provider,
)
from app.services.search import SearchHit

logger = logging.getLogger("app.chat")

REFUSAL_MESSAGE = (
    "I couldn't find enough evidence in the indexed documents to answer that. "
    "Try adding a relevant document or rephrasing the question."
)
MAX_HISTORY_CHARS = 2_000
CITATION_EXCERPT_CHARS = 300
_MARKER_RE = re.compile(r"\[S(\d+)\]")


@dataclass(frozen=True, slots=True)
class GroundedContext:
    sources: list[Source]
    history: list[ChatTurn]


def _history(conversation: Conversation, limit: int) -> list[ChatTurn]:
    turns = [
        ChatTurn(
            role=message.role.value,
            content=message.content[:MAX_HISTORY_CHARS],
        )
        for message in conversation.messages
        if message.role in (MessageRole.USER, MessageRole.ASSISTANT)
    ]
    return turns[-limit:] if limit > 0 else []


def _build_sources(hits: Sequence[SearchHit], max_context_tokens: int) -> list[Source]:
    budget = max(1, max_context_tokens) * 4
    used = 0
    sources: list[Source] = []
    for hit in hits:
        text = hit.text.strip()
        if not text:
            continue
        cost = len(text) + 120
        if sources and used + cost > budget:
            break
        if not sources and len(text) + 120 > budget:
            text = text[:budget]
            cost = len(text) + 120
        sources.append(
            Source(
                marker=f"S{len(sources) + 1}",
                document_id=hit.document_id,
                filename=hit.filename,
                page_number=hit.page_number,
                chunk_index=hit.chunk_index,
                text=text,
            )
        )
        used += cost
    return sources


def _citations(answer: str, sources: Sequence[Source]) -> list[dict[str, Any]]:
    citations: list[dict[str, Any]] = []
    seen: set[int] = set()
    for match in _MARKER_RE.finditer(answer):
        number = int(match.group(1))
        if number in seen or not 1 <= number <= len(sources):
            continue
        seen.add(number)
        source = sources[number - 1]
        citations.append(
            {
                "document_id": str(source.document_id),
                "filename": source.filename,
                "page": source.page_number,
                "chunk_index": source.chunk_index,
                "chunk_id": f"{source.document_id}:{source.chunk_index}",
                "excerpt": source.text[:CITATION_EXCERPT_CHARS],
            }
        )
    return citations


def _usage(answer: str, question: str, context: GroundedContext) -> dict[str, int]:
    prompt_chars = (
        len(question)
        + sum(len(turn.content) for turn in context.history)
        + sum(len(source.text) for source in context.sources)
    )
    prompt_tokens = max(1, prompt_chars // 4)
    completion_tokens = max(1, len(answer) // 4)
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }


def _event(name: str, payload: Any) -> str:
    return f"event: {name}\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"


class _CitationFilter:
    """Remove invalid source markers from a token stream, even when split."""

    def __init__(self, source_count: int) -> None:
        self._source_count = source_count
        self._buffer = ""

    def feed(self, chunk: str) -> str:
        self._buffer += chunk
        output: list[str] = []
        while self._buffer:
            start = self._buffer.find("[")
            if start < 0:
                output.append(self._buffer)
                self._buffer = ""
                break
            if start:
                output.append(self._buffer[:start])
                self._buffer = self._buffer[start:]

            end = self._buffer.find("]")
            if end < 0:
                if len(self._buffer) > 8:
                    output.append(self._buffer[0])
                    self._buffer = self._buffer[1:]
                    continue
                break

            candidate = self._buffer[: end + 1]
            match = _MARKER_RE.fullmatch(candidate)
            if match is not None:
                number = int(match.group(1))
                if 1 <= number <= self._source_count:
                    output.append(candidate)
                self._buffer = self._buffer[end + 1 :]
                continue

            output.append(self._buffer[0])
            self._buffer = self._buffer[1:]
        return "".join(output)

    def flush(self) -> str:
        remaining, self._buffer = self._buffer, ""
        match = _MARKER_RE.fullmatch(remaining)
        if match is None:
            return remaining
        number = int(match.group(1))
        return remaining if 1 <= number <= self._source_count else ""


def _chunks(text: str, size: int = 32) -> list[str]:
    return [text[start : start + size] for start in range(0, len(text), size)]


async def stream_chat_response(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    conversation_id: uuid.UUID,
    question: str,
) -> AsyncIterator[str]:
    """Yield server-sent events for one grounded answer.

    Events: ``meta`` (ids and title), ``token`` (answer delta), ``citations``
    (validated sources), ``done`` (persisted message and usage) and ``error``.
    The user message is persisted before generation; the assistant message is
    persisted only once a complete answer exists.
    """
    cleaned = question.strip()
    if not cleaned:
        raise BadRequestError("Message content must not be empty.")

    started = time.perf_counter()
    settings = get_settings()
    conversation = await conversation_service.get_conversation(
        db,
        owner_id=owner_id,
        conversation_id=conversation_id,
        with_messages=True,
    )
    history = _history(conversation, settings.max_history_messages)
    scope_ids = [document.id for document in conversation.documents] or None
    page = await search_service.search_documents(
        db,
        owner_id=owner_id,
        # Retrieval has a tighter query cap than chat; the full question still
        # reaches the prompt below.
        query=cleaned[: search_service.MAX_QUERY_LENGTH],
        document_ids=scope_ids,
        page=1,
        page_size=settings.retrieval_top_k,
    )
    sources = _build_sources(page.items, settings.max_context_tokens)
    context = GroundedContext(sources=sources, history=history)

    provider = None
    if sources:
        try:
            provider = get_llm_provider()
        except LLMError as exc:
            yield _event("error", {"message": exc.message})
            return

    if conversation.title == conversation_service.DEFAULT_TITLE and not conversation.messages:
        conversation.title = cleaned[:80]

    user_message = await conversation_service.record_message(
        db,
        conversation=conversation,
        role=MessageRole.USER,
        content=cleaned,
    )
    yield _event(
        "meta",
        {
            "conversation_id": str(conversation.id),
            "user_message_id": str(user_message.id),
            "title": conversation.title,
        },
    )

    if not sources:
        answer = REFUSAL_MESSAGE
        for chunk in _chunks(answer):
            yield _event("token", {"delta": chunk})
        assistant = await conversation_service.record_message(
            db,
            conversation=conversation,
            role=MessageRole.ASSISTANT,
            content=answer,
            citations=[],
            token_usage=_usage(answer, cleaned, context),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        yield _event("citations", [])
        yield _event(
            "done",
            {
                "message_id": str(assistant.id),
                "usage": assistant.token_usage,
                "latency_ms": assistant.latency_ms,
            },
        )
        return

    assert provider is not None
    prompt = RagPrompt(question=cleaned, sources=sources, history=history)
    marker_filter = _CitationFilter(len(sources))
    parts: list[str] = []
    try:
        async for delta in provider.stream_answer(prompt):
            filtered = marker_filter.feed(delta)
            if filtered:
                parts.append(filtered)
                yield _event("token", {"delta": filtered})
        tail = marker_filter.flush()
        if tail:
            parts.append(tail)
            yield _event("token", {"delta": tail})
    except LLMError as exc:
        logger.warning("Chat generation failed")
        yield _event("error", {"message": exc.message})
        return
    except Exception:
        logger.exception("Unexpected chat generation failure")
        yield _event(
            "error",
            {"message": "The answer could not be generated. Please try again."},
        )
        return

    answer = "".join(parts).strip()
    if not answer:
        yield _event(
            "error",
            {"message": "The chat model returned an empty answer. Please try again."},
        )
        return

    citations = _citations(answer, sources)
    assistant = await conversation_service.record_message(
        db,
        conversation=conversation,
        role=MessageRole.ASSISTANT,
        content=answer,
        citations=citations,
        token_usage=_usage(answer, cleaned, context),
        model_name=settings.llm_model,
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    yield _event("citations", citations)
    yield _event(
        "done",
        {
            "message_id": str(assistant.id),
            "usage": assistant.token_usage,
            "latency_ms": assistant.latency_ms,
        },
    )


__all__ = ["REFUSAL_MESSAGE", "GroundedContext", "stream_chat_response"]
