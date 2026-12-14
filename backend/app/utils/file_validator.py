"""File validation and filename sanitization helpers for uploaded resumes."""

from io import BytesIO
from pathlib import Path
import re
import zipfile

from fastapi import HTTPException, UploadFile, status

from app.config import get_settings

ALLOWED_EXTENSIONS = {".pdf", ".docx"}
PDF_MAGIC = b"%PDF-"
ZIP_MAGICS = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")


def sanitize_filename(filename: str) -> str:
    """Return a filesystem-safe filename preserving the original extension."""
    name = Path(filename).name
    stem = Path(name).stem
    suffix = Path(name).suffix.lower()
    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "resume"
    return f"{safe_stem}{suffix}"


def _is_valid_pdf_content(content: bytes) -> bool:
    """Check that the byte payload begins with a valid PDF header."""
    return content.lstrip().startswith(PDF_MAGIC)


def _is_valid_docx_content(content: bytes) -> bool:
    """Check that the byte payload is a valid ZIP archive containing DOCX entries."""
    if not content.startswith(ZIP_MAGICS):
        return False
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            names = set(archive.namelist())
            return "[Content_Types].xml" in names and "word/document.xml" in names
    except zipfile.BadZipFile:
        return False


async def validate_resume_file(file: UploadFile) -> tuple[str, str, bytes]:
    """Validate uploaded file extension, size, and binary content.

    Returns:
        Tuple of (sanitized_original_filename, normalized_extension, file_bytes).
    """
    settings = get_settings()

    if not file.filename or not file.filename.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file must have a valid filename.",
        )

    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported file type '{extension or 'unknown'}'. Allowed types: PDF, DOCX.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > settings.max_file_size_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the maximum allowed size of {settings.MAX_FILE_SIZE_MB} MB.",
        )

    if extension == ".pdf" and not _is_valid_pdf_content(content):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file content. The file does not match the PDF format.",
        )

    if extension == ".docx" and not _is_valid_docx_content(content):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid DOCX file content. The file does not match the DOCX format.",
        )

    safe_name = sanitize_filename(file.filename)
    return safe_name, extension.lstrip("."), content
