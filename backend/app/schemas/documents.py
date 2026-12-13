"""Document API contracts."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus


class DocumentPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    original_filename: str
    mime_type: str
    file_size: int
    page_count: int | None
    status: DocumentStatus
    checksum: str
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    indexed_at: datetime | None


class DocumentStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: DocumentStatus
    page_count: int | None
    error_message: str | None
    indexed_at: datetime | None


class DocumentPageChunk(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    chunk_index: int
    page_number: int
    content: str


class DocumentPageResponse(BaseModel):
    document_id: uuid.UUID
    page_number: int
    page_count: int | None
    chunks: list[DocumentPageChunk]
