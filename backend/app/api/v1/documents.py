"""REST endpoints for binary uploads and ingestion polling.

Listing, renaming and deletion deliberately live in GraphQL. Keeping this
module small makes the multipart and file-system boundary easy to review.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.database import get_db
from app.schemas.documents import DocumentPublic, DocumentStatusResponse
from app.services.documents import get_document
from app.services.uploads import create_document_from_upload

router = APIRouter(prefix="/documents", tags=["documents"])


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    response_model=DocumentPublic,
    responses={
        413: {"description": "The file exceeds the configured upload limit."},
        415: {"description": "The file is not a PDF."},
    },
    summary="Upload a PDF and queue ingestion",
)
async def upload_document(
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    file: Annotated[UploadFile, File(description="PDF document to ingest")],
) -> DocumentPublic:
    document = await create_document_from_upload(
        db,
        owner_id=current_user.id,
        upload=file,
    )
    return DocumentPublic.model_validate(document)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    responses={404: {"description": "Document not found."}},
    summary="Poll ingestion status",
)
async def document_status(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DocumentStatusResponse:
    document = await get_document(db, owner_id=current_user.id, document_id=document_id)
    return DocumentStatusResponse.model_validate(document)
