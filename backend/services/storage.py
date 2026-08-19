"""
Upload storage.

Filenames are generated server-side from a UUID and the content type — never
derived from the client's filename — so a crafted name such as
``../../database/aeg_database.db`` cannot escape the upload directory or
overwrite anything. The original name is returned for display only.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any, Dict, Set

from core.config import settings

UPLOAD_DIR: Path = settings.UPLOAD_DIR

# Content types instructors legitimately upload as learning material.
ALLOWED_CONTENT_TYPES: Set[str] = {
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-powerpoint",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain",
    "text/markdown",
    "text/csv",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/svg+xml",
    "video/mp4",
    "video/webm",
    "audio/mpeg",
    "audio/wav",
    "application/zip",
}

# Extension chosen from the *content type*, not the client's filename.
_EXTENSION_BY_TYPE: Dict[str, str] = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "text/plain": ".txt",
    "text/markdown": ".md",
    "text/csv": ".csv",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
    "image/svg+xml": ".svg",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "application/zip": ".zip",
}

_SUBDIR_BY_PREFIX = (
    ("application/pdf", "pdfs"),
    ("video/", "videos"),
    ("audio/", "audio"),
    ("image/", "images"),
)

_UNSAFE_DISPLAY = re.compile(r"[\r\n\x00]")


def ensure_upload_dirs() -> None:
    """Create the upload subdirectories."""
    for subdir in ("pdfs", "videos", "images", "audio", "documents"):
        (UPLOAD_DIR / subdir).mkdir(parents=True, exist_ok=True)


def get_subdir(content_type: str) -> str:
    """Map a content type to its storage subdirectory."""
    lowered = (content_type or "").lower()
    for prefix, subdir in _SUBDIR_BY_PREFIX:
        if lowered.startswith(prefix):
            return subdir
    return "documents"


def safe_display_name(original: str) -> str:
    """Sanitise a client filename for display and storage in the database."""
    name = Path(original or "file").name
    name = _UNSAFE_DISPLAY.sub("", name).strip()
    return name[:200] or "file"


def human_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    kilobytes = num_bytes / 1024
    if kilobytes < 1024:
        return f"{kilobytes:.1f} KB"
    megabytes = kilobytes / 1024
    if megabytes < 1024:
        return f"{megabytes:.1f} MB"
    return f"{megabytes / 1024:.2f} GB"


async def save_upload(
    file_content: bytes, original_filename: str, content_type: str
) -> Dict[str, Any]:
    """Persist an upload and return its public URL plus metadata."""
    ensure_upload_dirs()

    lowered = (content_type or "").lower()
    extension = _EXTENSION_BY_TYPE.get(lowered, ".bin")
    subdir = get_subdir(lowered)

    # Server-generated name: no part of the client's input reaches the path.
    stored_name = f"{uuid.uuid4().hex}{extension}"
    target = (UPLOAD_DIR / subdir / stored_name).resolve()

    # Defence in depth — verify the resolved path is still inside UPLOAD_DIR.
    root = UPLOAD_DIR.resolve()
    if not target.is_relative_to(root):
        raise ValueError("Resolved upload path escaped the upload directory.")

    target.write_bytes(file_content)

    return {
        "url": f"/uploads/{subdir}/{stored_name}",
        "storedName": stored_name,
        "filename": safe_display_name(original_filename),
        "size": human_size(len(file_content)),
        "size_bytes": len(file_content),
        "type": lowered,
    }
