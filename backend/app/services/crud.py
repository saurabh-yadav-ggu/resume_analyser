"""CRUD utility functions for Resume and Analysis database operations."""

from pathlib import Path
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models.resume import Analysis, Resume


def create_resume(
    db: Session,
    filename: str,
    file_path: str,
    extracted_text: str = "",
) -> Resume:
    """Create and persist a new Resume record."""
    resume = Resume(
        filename=filename,
        file_path=file_path,
        extracted_text=extracted_text,
    )
    try:
        db.add(resume)
        db.commit()
        db.refresh(resume)
        return resume
    except SQLAlchemyError:
        db.rollback()
        raise


def get_resume(db: Session, resume_id: int) -> Optional[Resume]:
    """Retrieve a single Resume by ID, or None if not found."""
    stmt = (
        select(Resume)
        .options(joinedload(Resume.analyses))
        .where(Resume.id == resume_id)
    )
    return db.execute(stmt).unique().scalar_one_or_none()


def list_resumes(db: Session, limit: int = 50) -> List[Resume]:
    """Return uploaded resumes ordered newest-first with their analysis counts."""
    stmt = (
        select(Resume)
        .options(joinedload(Resume.analyses))
        .order_by(Resume.created_at.desc())
        .limit(limit)
    )
    return list(db.execute(stmt).unique().scalars().all())


def create_analysis(
    db: Session,
    resume_id: int,
    job_description: Optional[str],
    match_score: float,
    analysis_result: str,
) -> Analysis:
    """Create and persist a new Analysis record linked to a Resume."""
    resume = db.get(Resume, resume_id)
    if resume is None:
        raise ValueError(f"Resume with id {resume_id} does not exist.")

    analysis = Analysis(
        resume_id=resume_id,
        job_description=job_description,
        match_score=match_score,
        analysis_result=analysis_result,
    )
    try:
        db.add(analysis)
        db.commit()
        db.refresh(analysis)
        return analysis
    except SQLAlchemyError:
        db.rollback()
        raise


def get_analysis(db: Session, analysis_id: int) -> Optional[Analysis]:
    """Retrieve a single Analysis record with its parent Resume, or None if not found."""
    stmt = (
        select(Analysis)
        .options(joinedload(Analysis.resume))
        .where(Analysis.id == analysis_id)
    )
    return db.execute(stmt).scalar_one_or_none()


def get_analysis_history(
    db: Session,
    resume_id: Optional[int] = None,
    limit: int = 50,
) -> List[Analysis]:
    """Retrieve analysis history ordered newest-first, optionally filtered by resume_id."""
    stmt = (
        select(Analysis)
        .options(joinedload(Analysis.resume))
        .order_by(Analysis.created_at.desc())
        .limit(limit)
    )
    if resume_id is not None:
        stmt = stmt.where(Analysis.resume_id == resume_id)
    return list(db.execute(stmt).scalars().all())


def delete_resume_safely(
    db: Session,
    resume_id: int,
    remove_file: bool = True,
) -> bool:
    """Safely delete a Resume and its related Analyses, only removing files inside uploads/."""
    resume = db.get(Resume, resume_id)
    if resume is None:
        return False

    stored_path = Path(resume.file_path)
    try:
        db.delete(resume)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    if remove_file:
        upload_root = get_settings().upload_path.resolve()
        try:
            resolved_file = stored_path.resolve()
            if (
                resolved_file.is_relative_to(upload_root)
                and resolved_file != upload_root
                and resolved_file.exists()
                and resolved_file.is_file()
            ):
                resolved_file.unlink(missing_ok=True)
        except OSError:
            # Database deletion already succeeded; do not fail if file cleanup encounters an OS error
            pass

    return True
