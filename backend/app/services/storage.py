"""Safe storage of uploaded PDFs."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import PayloadTooLargeError, UnsupportedMediaTypeError

logger = logging.getLogger("app.storage")

_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")
_PDF_MAGIC = b"%PDF-"
_READ_CHUNK = 1024 * 1024


@dataclass(slots=True)
class StoredUpload:
    path: Path
    size: int
    checksum: str
    original_filename: str


def sanitize_filename(filename: str | None) -> str:
    """Strip paths and control characters, keeping a human-readable name."""
    candidate = (filename or "document.pdf").replace("\\", "/").split("/")[-1]
    candidate = _CONTROL_CHARACTERS.sub("", candidate).strip().strip(".")
    if not candidate:
        candidate = "document.pdf"
    if not candidate.lower().endswith(".pdf"):
        candidate = f"{candidate}.pdf"
    if len(candidate) > 255:
        candidate = f"{candidate[:250]}.pdf"
    return candidate


def document_storage_path(owner_id: uuid.UUID, document_id: uuid.UUID) -> Path:
    return get_settings().upload_dir / str(owner_id) / f"{document_id}.pdf"


async def save_pdf_upload(
    upload: UploadFile,
    *,
    owner_id: uuid.UUID,
    document_id: uuid.UUID,
) -> StoredUpload:
    """Stream an upload to disk, enforcing size and PDF magic-byte checks.

    Files are written to a server-generated path; the client filename is only
    kept as the display name. Partial files are removed on any failure.
    """
    settings = get_settings()
    destination = document_storage_path(owner_id, document_id)
    destination.parent.mkdir(parents=True, exist_ok=True)

    max_bytes = settings.max_upload_bytes
    digest = hashlib.sha256()
    size = 0
    header = b""

    try:
        with destination.open("wb") as handle:
            while True:
                chunk = await upload.read(_READ_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise PayloadTooLargeError(
                        f"The file exceeds the {settings.max_upload_mb} MB limit."
                    )
                if not header:
                    header = chunk[:1024]
                digest.update(chunk)
                await run_in_threadpool(handle.write, chunk)
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    if size == 0:
        destination.unlink(missing_ok=True)
        raise UnsupportedMediaTypeError("The uploaded file is empty.")
    if _PDF_MAGIC not in header:
        destination.unlink(missing_ok=True)
        raise UnsupportedMediaTypeError("The uploaded file is not a valid PDF.")

    return StoredUpload(
        path=destination,
        size=size,
        checksum=digest.hexdigest(),
        original_filename=sanitize_filename(upload.filename),
    )


async def remove_stored_file(path: str | Path) -> None:
    """Best-effort file removal; missing files are not an error."""
    target = Path(path)
    try:
        await run_in_threadpool(target.unlink, missing_ok=True)
    except OSError:
        logger.warning("Could not remove stored file %s", target, exc_info=True)
