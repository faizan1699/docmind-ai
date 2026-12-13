"""Grounded AI tools: summaries, comparison, extraction, flashcards and quizzes.

Every item is derived from indexed chunks and carries citations. With
``LLM_PROVIDER=extractive`` (tests/offline) the deterministic extraction engine
is used. Hosted providers receive the same numbered sources and return JSON
whose markers are validated exactly like chat citations.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
import zlib
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import BadRequestError
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.citations import citations_from_text, sanitize_text
from app.services.documents import load_indexed_documents
from app.services.llm import LLMError, RagPrompt, Source, get_llm_provider

logger = logging.getLogger("app.tools")

ToolName = Literal["summary", "compare", "extract", "flashcards", "quiz"]
MAX_DOCUMENTS = 10
MAX_ITEMS = 10
MAX_CHUNKS_PER_DOCUMENT = 12
_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]{5,}")
_STOPWORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "against",
        "because",
        "before",
        "being",
        "between",
        "could",
        "document",
        "during",
        "every",
        "first",
        "following",
        "from",
        "further",
        "have",
        "having",
        "here",
        "into",
        "itself",
        "might",
        "other",
        "shall",
        "should",
        "since",
        "their",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "under",
        "until",
        "using",
        "where",
        "which",
        "while",
        "with",
        "would",
    }
)

_TOOL_INSTRUCTIONS = {
    "summary": "Summarise the documents as 3-6 concise key points.",
    "compare": "Compare the documents: shared themes, meaningful differences and unique details.",
    "extract": "Extract the most important facts, obligations or values as key points.",
    "flashcards": (
        "Create study flashcards. Each item's title is the question and " "content is the answer."
    ),
    "quiz": (
        "Create multiple-choice questions. Each item needs options, a correct "
        "answer and an explanation."
    ),
}

_TOOL_SCHEMA = """{
  "title": "short result title",
  "overview": "one or two sentence overview",
  "items": [
    {
      "title": "item heading or question",
      "content": "grounded text with [S#] markers",
      "options": ["only for quiz"],
      "answer": "only for quiz/flashcards",
      "explanation": "optional supporting text with [S#]"
    }
  ]
}"""


@dataclass(frozen=True, slots=True)
class ToolItem:
    title: str
    content: str
    citations: list[dict[str, Any]]
    options: list[str] = field(default_factory=list)
    answer: str | None = None
    explanation: str | None = None


@dataclass(frozen=True, slots=True)
class ToolResult:
    tool: str
    title: str
    overview: str
    items: list[ToolItem]
    citations: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class ContextSentence:
    text: str
    source: Source


@dataclass(frozen=True, slots=True)
class ToolContext:
    documents: list[Document]
    sources: list[Source]
    sentences: list[ContextSentence]


def _sample(rows: list[DocumentChunk], limit: int) -> list[DocumentChunk]:
    if len(rows) <= limit:
        return rows
    if limit <= 1:
        return rows[:1]
    step = (len(rows) - 1) / (limit - 1)
    return [rows[round(index * step)] for index in range(limit)]


async def _load_context(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    document_ids: Sequence[uuid.UUID],
) -> ToolContext:
    if not document_ids:
        raise BadRequestError("Select at least one document.")
    unique_ids = list(dict.fromkeys(document_ids))
    if len(unique_ids) > MAX_DOCUMENTS:
        raise BadRequestError(f"At most {MAX_DOCUMENTS} documents can be processed at once.")
    documents = await load_indexed_documents(
        db,
        owner_id=owner_id,
        document_ids=unique_ids,
    )

    statement = (
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(
            Document.owner_id == owner_id,
            Document.status == DocumentStatus.INDEXED,
            Document.id.in_(unique_ids),
        )
        .order_by(Document.created_at, DocumentChunk.chunk_index)
    )
    rows = (await db.execute(statement)).all()
    grouped: dict[uuid.UUID, list[DocumentChunk]] = defaultdict(list)
    for chunk, document in rows:
        grouped[document.id].append(chunk)

    sources: list[Source] = []
    sentences: list[ContextSentence] = []
    for document in documents:
        for chunk in _sample(grouped.get(document.id, []), MAX_CHUNKS_PER_DOCUMENT):
            source = Source(
                marker=f"S{len(sources) + 1}",
                document_id=document.id,
                filename=document.filename,
                page_number=chunk.page_number,
                chunk_index=chunk.chunk_index,
                text=chunk.content,
            )
            sources.append(source)
            for raw in _SENTENCE_RE.split(chunk.content):
                text = " ".join(raw.split())
                if 20 <= len(text) <= 320:
                    sentences.append(ContextSentence(text=text, source=source))

    if not sources:
        raise BadRequestError("The selected documents have no indexed text.")
    return ToolContext(documents=documents, sources=sources, sentences=sentences)


def _cite(source: Source, sources: Sequence[Source]) -> list[dict[str, Any]]:
    return citations_from_text(f"[{source.marker}]", sources)


def _with_marker(text: str, source: Source) -> str:
    return f"{text} [{source.marker}]"


def _dedupe_citations(citations: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    unique: list[dict[str, Any]] = []
    seen: set[str] = set()
    for citation in citations:
        key = str(citation.get("chunk_id", ""))
        if key in seen:
            continue
        seen.add(key)
        unique.append(citation)
    return unique


def _result(
    tool: str,
    title: str,
    overview: str,
    items: Sequence[ToolItem],
) -> ToolResult:
    citations = _dedupe_citations([citation for item in items for citation in item.citations])
    return ToolResult(
        tool=tool,
        title=title,
        overview=overview,
        items=list(items),
        citations=citations,
    )


def _summary(context: ToolContext, max_items: int) -> ToolResult:
    items: list[ToolItem] = []
    for document in context.documents:
        selected = [
            sentence for sentence in context.sentences if sentence.source.document_id == document.id
        ][:2]
        for sentence in selected:
            if len(items) >= max_items:
                break
            items.append(
                ToolItem(
                    title=f"Summary of {document.filename}",
                    content=_with_marker(sentence.text, sentence.source),
                    citations=_cite(sentence.source, context.sources),
                )
            )
        if len(items) >= max_items:
            break
    if not items:
        raise BadRequestError("The selected documents have no summarisable text.")
    return _result(
        "summary",
        "Document summary",
        f"Grounded summary across {len(context.documents)} document(s).",
        items,
    )


def _extract(context: ToolContext, max_items: int) -> ToolResult:
    items: list[ToolItem] = []
    for document in context.documents:
        selected = [
            sentence for sentence in context.sentences if sentence.source.document_id == document.id
        ][:2]
        for sentence in selected:
            if len(items) >= max_items:
                break
            items.append(
                ToolItem(
                    title=f"Key information · {document.filename}",
                    content=_with_marker(sentence.text, sentence.source),
                    citations=_cite(sentence.source, context.sources),
                )
            )
        if len(items) >= max_items:
            break
    if not items:
        raise BadRequestError("The selected documents have no extractable text.")
    return _result(
        "extract",
        "Key information",
        "The most salient grounded statements from the selected documents.",
        items,
    )


def _document_terms(context: ToolContext, document: Document) -> set[str]:
    terms: set[str] = set()
    for sentence in context.sentences:
        if sentence.source.document_id != document.id:
            continue
        for word in _WORD_RE.findall(sentence.text):
            lowered = word.lower()
            if lowered not in _STOPWORDS:
                terms.add(lowered)
    return terms


def _sentence_for_term(
    context: ToolContext,
    document: Document,
    term: str,
) -> ContextSentence | None:
    for sentence in context.sentences:
        if sentence.source.document_id == document.id and term in sentence.text.lower():
            return sentence
    return None


def _compare(context: ToolContext, max_items: int) -> ToolResult:
    if len(context.documents) < 2:
        raise BadRequestError("Select at least two documents to compare.")

    terms = {document.id: _document_terms(context, document) for document in context.documents}
    shared = set.intersection(*terms.values()) if terms else set()
    items: list[ToolItem] = []

    if shared:
        ranked = sorted(shared)[:6]
        citations: list[dict[str, Any]] = []
        for document in context.documents:
            sentence = _sentence_for_term(context, document, ranked[0])
            if sentence is not None:
                citations.extend(_cite(sentence.source, context.sources))
        items.append(
            ToolItem(
                title="Shared themes",
                content="Both documents discuss: " + ", ".join(ranked) + ".",
                citations=_dedupe_citations(citations),
            )
        )

    for document in context.documents:
        unique = sorted(terms[document.id] - shared)
        if not unique:
            continue
        sentence = _sentence_for_term(context, document, unique[0])
        if sentence is None:
            continue
        items.append(
            ToolItem(
                title=f"Only in {document.filename}",
                content=_with_marker(
                    "Distinctive terms include " + ", ".join(unique[:8]) + ".",
                    sentence.source,
                ),
                citations=_cite(sentence.source, context.sources),
            )
        )
        if len(items) >= max_items:
            break

    if len(items) < 2:
        for document in context.documents:
            selected = [
                sentence
                for sentence in context.sentences
                if sentence.source.document_id == document.id
            ][:1]
            for sentence in selected:
                items.append(
                    ToolItem(
                        title=f"Focus of {document.filename}",
                        content=_with_marker(sentence.text, sentence.source),
                        citations=_cite(sentence.source, context.sources),
                    )
                )
            if len(items) >= max_items:
                break

    return _result(
        "compare",
        "Document comparison",
        f"Compared {len(context.documents)} documents using shared and distinctive terms.",
        items,
    )


def _blank_sentence(sentence: str) -> tuple[str, str] | None:
    candidates = [word for word in _WORD_RE.findall(sentence) if word.lower() not in _STOPWORDS]
    if not candidates:
        return None
    answer = max(candidates, key=len)
    blanked = re.sub(
        rf"\b{re.escape(answer)}\b",
        "____",
        sentence,
        count=1,
        flags=re.IGNORECASE,
    )
    if "____" not in blanked:
        return None
    return blanked, answer


def _flashcards(context: ToolContext, max_items: int) -> ToolResult:
    items: list[ToolItem] = []
    for sentence in context.sentences:
        blanked = _blank_sentence(sentence.text)
        if blanked is None:
            continue
        question, answer = blanked
        items.append(
            ToolItem(
                title=f"Fill in the blank: {question}",
                content=answer,
                citations=_cite(sentence.source, context.sources),
                answer=answer,
                explanation=_with_marker(sentence.text, sentence.source),
            )
        )
        if len(items) >= max_items:
            break
    if not items:
        raise BadRequestError("The selected documents do not contain enough text for flashcards.")
    return _result(
        "flashcards",
        "Study flashcards",
        f"{len(items)} grounded flashcards generated from the selected documents.",
        items,
    )


def _quiz(context: ToolContext, max_items: int) -> ToolResult:
    items: list[ToolItem] = []
    all_words = sorted(
        {
            word
            for sentence in context.sentences
            for word in _WORD_RE.findall(sentence.text)
            if word.lower() not in _STOPWORDS
        }
    )
    for sentence in context.sentences:
        blanked = _blank_sentence(sentence.text)
        if blanked is None:
            continue
        question, answer = blanked
        distractors = [word for word in all_words if word.lower() != answer.lower()][:3]
        if len(distractors) < 2:
            continue
        options = [answer, *distractors]
        options.sort(key=lambda value: zlib.crc32(f"{sentence.text}:{value}".encode()))
        items.append(
            ToolItem(
                title=question,
                content="",
                citations=_cite(sentence.source, context.sources),
                options=options,
                answer=answer,
                explanation=_with_marker(sentence.text, sentence.source),
            )
        )
        if len(items) >= max_items:
            break
    if not items:
        raise BadRequestError("The selected documents do not contain enough text for a quiz.")
    return _result(
        "quiz",
        "Practice quiz",
        f"{len(items)} multiple-choice questions generated from the selected documents.",
        items,
    )


def _extractive_result(tool: ToolName, context: ToolContext, max_items: int) -> ToolResult:
    if tool == "summary":
        return _summary(context, max_items)
    if tool == "compare":
        return _compare(context, max_items)
    if tool == "extract":
        return _extract(context, max_items)
    if tool == "flashcards":
        return _flashcards(context, max_items)
    return _quiz(context, max_items)


def _extract_json(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The model did not return JSON.")
    payload = json.loads(text[start : end + 1])
    if not isinstance(payload, dict):
        raise ValueError("The model did not return a JSON object.")
    return payload


async def _llm_result(
    tool: ToolName,
    context: ToolContext,
    max_items: int,
) -> ToolResult:
    provider = get_llm_provider()
    schemas = (
        f"Return only JSON matching this shape:\n{_TOOL_SCHEMA}\n"
        f"Produce at most {max_items} items. Cite every factual claim with [S#]."
    )
    prompt = RagPrompt(
        question=f"{_TOOL_INSTRUCTIONS[tool]}\n\n{schemas}",
        sources=context.sources,
        history=[],
    )
    answer = "".join([delta async for delta in provider.stream_answer(prompt)])
    payload = _extract_json(answer)
    source_count = len(context.sources)

    items: list[ToolItem] = []
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("The model response is missing items.")
    for raw in raw_items[:max_items]:
        if not isinstance(raw, dict):
            continue
        content = sanitize_text(str(raw.get("content") or ""), source_count)
        title = sanitize_text(str(raw.get("title") or ""), source_count)
        explanation_value = raw.get("explanation")
        explanation = (
            sanitize_text(str(explanation_value), source_count)
            if explanation_value is not None
            else None
        )
        searchable = " ".join(part for part in (title, content, explanation or "") if part)
        citations = citations_from_text(searchable, context.sources)
        options = raw.get("options")
        option_values = [str(option) for option in options] if isinstance(options, list) else []
        items.append(
            ToolItem(
                title=title,
                content=content,
                citations=citations,
                options=option_values,
                answer=str(raw["answer"]) if raw.get("answer") is not None else None,
                explanation=explanation,
            )
        )
    if not items:
        raise ValueError("The model response contained no usable items.")
    return _result(
        tool,
        sanitize_text(str(payload.get("title") or tool.title()), source_count),
        sanitize_text(str(payload.get("overview") or ""), source_count),
        items,
    )


async def run_tool(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    tool: ToolName,
    document_ids: Sequence[uuid.UUID],
    max_items: int = 5,
) -> ToolResult:
    max_items = min(max(1, max_items), MAX_ITEMS)
    context = await _load_context(db, owner_id=owner_id, document_ids=document_ids)
    if tool == "compare" and len(context.documents) < 2:
        raise BadRequestError("Select at least two documents to compare.")

    if get_settings().llm_provider != "extractive":
        try:
            return await _llm_result(tool, context, max_items)
        except (LLMError, ValueError, TypeError, KeyError, json.JSONDecodeError):
            logger.warning("AI tool generation failed; using grounded extraction", exc_info=False)
    return _extractive_result(tool, context, max_items)


__all__ = ["ToolItem", "ToolName", "ToolResult", "run_tool"]
