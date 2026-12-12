"""Celery tasks for asynchronous document processing."""

from __future__ import annotations

import asyncio
import uuid

from app.services.ingestion import ingest_document
from app.workers.celery_app import celery_app


@celery_app.task(name="docmind.ingest_document")
def ingest_document_task(document_id: str) -> None:
    """Run the async ingestion pipeline inside the worker's sync process."""
    asyncio.run(ingest_document(uuid.UUID(document_id)))
