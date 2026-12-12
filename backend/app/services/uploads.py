"""Create documents from browser uploads and kick off ingestion.

Kept separate from document queries so the GraphQL layer never imports the
Celery worker or PDF tooling.
"""

from __future__ import annotations

import logging
import uuid

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import UnsupportedMediaTypeError
from app.models.document import Document, DocumentStatus
from app.services.ingestion import ingest_document
from app.services.storage import remove_stored_file, save_pdf_upload
from app.workers.tasks import ingest_document_task

logger = logging.getLogger("app.documents")


def _validate_content_type(upload: UploadFile) -> None:
    """Reject obvious non-PDFs before touching the disk.

    The magic-byte check in storage is the authoritative validation; this only
    avoids writing files whose declared type is already wrong.
    """
    content_type = (upload.content_type or "").split(";")[0].strip().lower()
    allowed = {value.lower() for value in get_settings().allowed_upload_types}
    if content_type not in allowed:
        raise UnsupportedMediaTypeError("Only PDF uploads are supported.")


async def _trigger_ingestion(db: AsyncSession, document: Document) -> None:
    """Run ingestion inline for development, or enqueue it for Celery."""
    if get_settings().ingestion_eager:
        await ingest_document(document.id)
        await db.refresh(document)
        return

    try:
        ingest_document_task.delay(str(document.id))
    except Exception:
        # The file and row remain so the user can see what happened; a retry
        # can be added later without losing the upload.
        logger.exception("Could not enqueue ingestion for %s", document.id)
        document.status = DocumentStatus.FAILED
        document.error_message = "Background processing is unavailable."
        await db.commit()


async def create_document_from_upload(
    db: AsyncSession,
    *,
    owner_id: uuid.UUID,
    upload: UploadFile,
) -> Document:
    """Persist an uploaded PDF and start its ingestion pipeline."""
    _validate_content_type(upload)

    document_id = uuid.uuid4()
    stored = await save_pdf_upload(
        upload,
        owner_id=owner_id,
        document_id=document_id,
    )

    document = Document(
        id=document_id,
        owner_id=owner_id,
        filename=stored.original_filename,
        original_filename=stored.original_filename,
        storage_path=str(stored.path),
        file_size=stored.size,
        checksum=stored.checksum,
        status=DocumentStatus.QUEUED,
    )
    db.add(document)
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await remove_stored_file(stored.path)
        raise

    await _trigger_ingestion(db, document)
    return document
