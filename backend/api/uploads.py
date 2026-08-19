"""
File upload API.

Staff-only, with validation the original lacked: it accepted any file of any
size from any anonymous caller and wrote it under a path derived from the
client-supplied filename's extension.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from api.deps import require_staff
from core.config import settings
from models.domain import UserDB
from services.storage import ALLOWED_CONTENT_TYPES, save_upload

router = APIRouter(prefix="/api/uploads", tags=["Uploads"])


@router.post("/file", status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    _: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Upload a learning-material file."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="A filename is required.")

    content_type = (file.content_type or "application/octet-stream").lower()
    if content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=415,
            detail=(
                f"Unsupported file type {content_type!r}. Allowed: "
                + ", ".join(sorted(ALLOWED_CONTENT_TYPES))
            ),
        )

    # Read in bounded chunks so an oversized upload is rejected before it is
    # fully buffered in memory.
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > settings.MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"File exceeds the "
                    f"{settings.MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit."
                ),
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")

    result = await save_upload(b"".join(chunks), file.filename, content_type)
    return {
        "url": result["url"],
        "filename": result["filename"],
        "size": result["size"],
        "sizeBytes": result["size_bytes"],
        "type": result["type"],
        "hint": (
            "To make this material usable by the recommendation engine, register it "
            "with POST /api/modules/{module_id}/materials including content_text."
        ),
    }


@router.get("/limits")
def upload_limits(_: UserDB = Depends(require_staff)) -> Dict[str, Any]:
    """Advertise the upload constraints so the UI can validate client-side."""
    return {
        "maxBytes": settings.MAX_UPLOAD_BYTES,
        "maxMegabytes": settings.MAX_UPLOAD_BYTES // (1024 * 1024),
        "allowedContentTypes": sorted(ALLOWED_CONTENT_TYPES),
    }
