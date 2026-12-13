"""REST endpoints for binary uploads and ingestion polling.

Listing, renaming and deletion deliberately live in GraphQL. Keeping this
module small makes the multipart and file-system boundary easy to review.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.schemas.documents import (
    DocumentPageChunk,
    DocumentPageResponse,
    DocumentPublic,
    DocumentStatusResponse,
)
from app.services.documents import get_document, get_document_page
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


@router.get(
    "/{document_id}/file",
    response_class=FileResponse,
    responses={404: {"description": "Document or stored file not found."}},
    summary="Stream the original PDF for the authenticated owner",
)
async def document_file(
    document_id: uuid.UUID,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FileResponse:
    document = await get_document(db, owner_id=current_user.id, document_id=document_id)
    path = Path(document.storage_path)
    if not path.is_file():
        raise NotFoundError("Document file not found.")
    return FileResponse(
        path,
        media_type="application/pdf",
        filename=document.filename,
        content_disposition_type="inline",
        headers={
            "Cache-Control": "private, max-age=60",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/{document_id}/pages/{page_number}",
    response_model=DocumentPageResponse,
    responses={404: {"description": "Document or page not found."}},
    summary="Read one page's indexed chunks for citation highlighting",
)
async def document_page(
    document_id: uuid.UUID,
    page_number: int,
    current_user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DocumentPageResponse:
    document, chunks = await get_document_page(
        db,
        owner_id=current_user.id,
        document_id=document_id,
        page_number=page_number,
    )
    return DocumentPageResponse(
        document_id=document.id,
        page_number=page_number,
        page_count=document.page_count,
        chunks=[DocumentPageChunk.model_validate(chunk) for chunk in chunks],
    )
