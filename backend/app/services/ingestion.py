"""Background-friendly document ingestion pipeline."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.models.document import Document, DocumentChunk, DocumentStatus
from app.services.embeddings import EmbeddingError, embed_texts
from app.services.extraction import IngestionError, chunk_pages, extract_pages
from app.services.vector_store import VectorRecord, VectorStoreError, get_vector_store

logger = logging.getLogger("app.ingestion")


async def _mark_failed(
    db: AsyncSession,
    document_id: uuid.UUID,
    message: str,
    code: str,
    *,
    page_count: int | None = None,
) -> None:
    db.expire_all()
    document = await db.get(Document, document_id)
    if document is None:
        return
    document.status = DocumentStatus.FAILED
    document.error_message = message[:2000]
    if page_count is not None:
        document.page_count = page_count
    document.doc_metadata = {
        **(document.doc_metadata or {}),
        "ingestion_error_code": code,
    }
    await db.commit()


async def ingest_document(document_id: uuid.UUID) -> None:
    """Extract, chunk and persist a document.

    Idempotent: re-running replaces existing chunks. Any failure is recorded on
    the document instead of being lost inside a worker log.
    """
    settings = get_settings()
    async with AsyncSessionLocal() as db:
        document = await db.get(Document, document_id)
        if document is None:
            logger.warning("Ingestion requested for missing document %s", document_id)
            return

        document.status = DocumentStatus.PROCESSING
        document.error_message = None
        await db.commit()

        page_count: int | None = None
        try:
            pages = await run_in_threadpool(
                extract_pages,
                document.storage_path,
                max_pages=settings.max_pages_per_document,
            )
            page_count = len(pages)
            specs = chunk_pages(
                pages,
                chunk_size=settings.chunk_size,
                chunk_overlap=settings.chunk_overlap,
            )
            if not specs:
                raise IngestionError(
                    "No extractable text found. This looks like a scanned PDF; OCR is not enabled.",
                    code="no_extractable_text",
                )

            try:
                embeddings = await embed_texts([spec.content for spec in specs])
            except EmbeddingError as exc:
                raise IngestionError(
                    "Embedding generation failed.", code="embedding_failed"
                ) from exc

            records = [
                VectorRecord(
                    id=f"{document.id}:{spec.index}",
                    embedding=tuple(vector),
                    text=spec.content,
                    owner_id=document.owner_id,
                    document_id=document.id,
                    chunk_index=spec.index,
                    page_number=spec.page_number,
                    filename=document.filename,
                )
                for spec, vector in zip(specs, embeddings, strict=True)
            ]

            try:
                store = get_vector_store()
                # Re-indexing must replace vectors, not accumulate duplicates.
                await store.delete_document(owner_id=document.owner_id, document_id=document.id)
                await store.upsert(records)
            except VectorStoreError as exc:
                raise IngestionError("Vector indexing failed.", code="vector_index_failed") from exc

            await db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
            for spec, record in zip(specs, records, strict=True):
                db.add(
                    DocumentChunk(
                        document_id=document.id,
                        chunk_index=spec.index,
                        content=spec.content,
                        page_number=spec.page_number,
                        token_count=spec.token_count,
                        vector_id=record.id,
                    )
                )

            document.page_count = page_count
            document.vector_collection = store.collection_name
            document.status = DocumentStatus.INDEXED
            document.indexed_at = datetime.now(tz=UTC)
            document.error_message = None
            document.doc_metadata = {
                **(document.doc_metadata or {}),
                "chunk_count": len(specs),
                "text_pages": sum(1 for page in pages if page.strip()),
                "embedding_provider": settings.embedding_provider,
                "embedding_model": settings.embedding_model,
                "embedding_dimensions": settings.embedding_dimensions,
            }
            await db.commit()
            logger.info("Indexed document %s (%s chunks)", document.id, len(specs))
        except IngestionError as exc:
            await db.rollback()
            await _mark_failed(db, document_id, str(exc), exc.code, page_count=page_count)
            logger.warning("Ingestion failed for %s: %s", document_id, exc.code)
        except Exception:
            await db.rollback()
            logger.exception("Unexpected ingestion failure for %s", document_id)
            await _mark_failed(
                db,
                document_id,
                "Document processing failed unexpectedly.",
                "internal_error",
                page_count=page_count,
            )
