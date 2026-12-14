"""API routes for uploading, listing, inspecting, and deleting resumes."""

import logging
from pathlib import Path
from typing import List
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.schemas.analysis import (
    DeleteResumeResponse,
    ResumeListItem,
    ResumeTextResponse,
    ResumeUploadResponse,
)
from app.services.crud import create_resume, delete_resume_safely, get_resume, list_resumes
from app.services.resume_parser import extract_resume_text
from app.utils.file_validator import validate_resume_file

logger = logging.getLogger("app.routes.resume")
router = APIRouter(prefix="/api/resumes", tags=["Resumes"])


@router.get("", response_model=List[ResumeListItem])
def get_resumes(db: Session = Depends(get_db)) -> List[ResumeListItem]:
    """List uploaded resumes ordered newest-first."""
    resumes = list_resumes(db=db)
    return [
        ResumeListItem(
            resume_id=item.id,
            filename=item.filename,
            character_count=len(item.extracted_text or ""),
            analysis_count=len(item.analyses),
            created_at=item.created_at,
        )
        for item in resumes
    ]


@router.post(
    "/upload",
    response_model=ResumeUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_resume(
    file: UploadFile = File(..., description="Resume file in PDF or DOCX format (max 5 MB)."),
    db: Session = Depends(get_db),
) -> ResumeUploadResponse:
    """Validate, store, extract text from, and register an uploaded PDF or DOCX resume."""
    settings = get_settings()
    safe_name, _file_ext, content = await validate_resume_file(file)

    unique_filename = f"{uuid4().hex}_{safe_name}"
    stored_path: Path = settings.upload_path / unique_filename

    try:
        stored_path.write_bytes(content)
    except OSError as exc:
        logger.exception("Failed to write uploaded file to disk: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to store the uploaded file.",
        ) from exc

    try:
        extracted_text = extract_resume_text(stored_path)
    except HTTPException:
        stored_path.unlink(missing_ok=True)
        raise

    try:
        resume = create_resume(
            db=db,
            filename=safe_name,
            file_path=str(stored_path),
            extracted_text=extracted_text,
        )
    except SQLAlchemyError as exc:
        stored_path.unlink(missing_ok=True)
        logger.exception("Failed to save resume metadata to database: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save resume metadata.",
        ) from exc

    return ResumeUploadResponse(
        resume_id=resume.id,
        filename=resume.filename,
        status="uploaded",
    )


@router.get(
    "/{resume_id}/text",
    response_model=ResumeTextResponse,
    summary="Get extracted resume text (Development only)",
)
def get_resume_extracted_text(
    resume_id: int,
    db: Session = Depends(get_db),
) -> ResumeTextResponse:
    """Return extracted text for a resume in DEBUG mode; disabled in production without auth."""
    settings = get_settings()
    if not settings.DEBUG:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This development endpoint is disabled when DEBUG is False.",
        )

    resume = get_resume(db, resume_id)
    if resume is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Resume with id {resume_id} not found.",
        )

    return ResumeTextResponse(
        resume_id=resume.id,
        filename=resume.filename,
        extracted_text=resume.extracted_text,
        character_count=len(resume.extracted_text),
        created_at=resume.created_at,
    )


@router.delete("/{resume_id}", response_model=DeleteResumeResponse)
def delete_resume(
    resume_id: int,
    db: Session = Depends(get_db),
) -> DeleteResumeResponse:
    """Delete a resume, its associated analyses, and its stored upload file."""
    deleted = delete_resume_safely(db=db, resume_id=resume_id, remove_file=True)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Resume with id {resume_id} not found.",
        )

    return DeleteResumeResponse(
        resume_id=resume_id,
        status="deleted",
        message="Resume, associated analyses, and uploaded file deleted.",
    )
