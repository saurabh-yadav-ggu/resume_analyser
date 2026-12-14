"""Resume text extraction service using PyMuPDF (PDF) and python-docx (DOCX)."""

from pathlib import Path
import re
from typing import Union

import docx
import pymupdf
from fastapi import HTTPException, status


class ResumeParseError(Exception):
    """Raised when a resume cannot be parsed or contains no extractable text."""

    def __init__(self, message: str, status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _normalize_text(raw_text: str) -> str:
    """Preserve readable paragraphs and useful line breaks while trimming excess whitespace."""
    lines = [line.rstrip() for line in raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    joined = "\n".join(lines)
    # Collapse 3+ blank lines into a single paragraph break
    normalized = re.sub(r"\n{3,}", "\n\n", joined)
    return normalized.strip()


def extract_text_from_pdf(file_path: Union[str, Path]) -> str:
    """Extract selectable text from a PDF file using PyMuPDF.

    Raises:
        ResumeParseError: If the PDF is corrupted, empty, or scanned without selectable text.
    """
    path = Path(file_path)
    if not path.exists():
        raise ResumeParseError("PDF file not found on disk.", status.HTTP_404_NOT_FOUND)

    try:
        with pymupdf.open(str(path)) as document:
            page_count = len(document)
            if page_count == 0:
                raise ResumeParseError("The uploaded PDF contains no pages.")

            pages_text: list[str] = []
            for page in document:
                text = page.get_text("text")
                if text and text.strip():
                    pages_text.append(text.strip())
    except ResumeParseError:
        raise
    except Exception as exc:
        raise ResumeParseError(f"Corrupted or unreadable PDF file: {exc}") from exc

    combined = _normalize_text("\n\n".join(pages_text))
    if not combined:
        raise ResumeParseError(
            "No selectable text was found in this PDF. It appears to be a scanned or image-based PDF, "
            "and OCR is not implemented in this MVP. Please upload a text-based PDF or DOCX file."
        )

    return combined


def extract_text_from_docx(file_path: Union[str, Path]) -> str:
    """Extract paragraph and table text from a DOCX file using python-docx.

    Raises:
        ResumeParseError: If the DOCX is corrupted or contains no extractable text.
    """
    path = Path(file_path)
    if not path.exists():
        raise ResumeParseError("DOCX file not found on disk.", status.HTTP_404_NOT_FOUND)

    try:
        document = docx.Document(str(path))
        parts: list[str] = []

        for paragraph in document.paragraphs:
            text = paragraph.text.strip()
            if text:
                parts.append(text)

        for table in document.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
    except Exception as exc:
        raise ResumeParseError(f"Corrupted or unreadable DOCX file: {exc}") from exc

    combined = _normalize_text("\n".join(parts))
    if not combined:
        raise ResumeParseError("The uploaded DOCX document is empty or contains no extractable text.")

    return combined


def extract_resume_text(file_path: Union[str, Path]) -> str:
    """Extract readable text from a PDF or DOCX resume file."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    try:
        if suffix == ".pdf":
            return extract_text_from_pdf(path)
        if suffix == ".docx":
            return extract_text_from_docx(path)
        raise ResumeParseError(
            f"Unsupported file extension '{suffix}'. Expected .pdf or .docx.",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
        )
    except ResumeParseError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
