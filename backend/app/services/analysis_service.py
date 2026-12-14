"""Service layer orchestrating resume retrieval, Gemini evidence extraction, scoring, and DB persistence."""

import json
import logging
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.resume import Analysis, Resume
from app.schemas.analysis import (
    DEFAULT_SCORE_DISCLAIMER,
    AnalysisHistoryItem,
    CategoryScoreBreakdown,
    FullAnalysisResponse,
    GeminiAnalysisOutput,
    JobDescriptionRequest,
    JobDescriptionResponse,
)
from app.services.crud import create_analysis, get_analysis, get_analysis_history
from app.services.gemini_service import analyze_resume_with_gemini
from app.services.scoring_service import calculate_weighted_score, get_score_label

logger = logging.getLogger("app.services.analysis")


def _get_resume_or_404(db: Session, resume_id: int) -> Resume:
    """Fetch a Resume by primary key or raise HTTP 404."""
    resume = db.get(Resume, resume_id)
    if resume is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Resume with id {resume_id} not found.",
        )
    return resume


def submit_job_description(
    db: Session,
    payload: JobDescriptionRequest,
) -> JobDescriptionResponse:
    """Validate resume existence and create a pending Analysis record for the job description."""
    resume = _get_resume_or_404(db, payload.resume_id)

    initial_metadata = json.dumps(
        {
            "status": "pending_analysis",
            "job_title": payload.job_title,
            "company_name": payload.company_name,
        }
    )

    try:
        analysis = create_analysis(
            db=db,
            resume_id=resume.id,
            job_description=payload.job_description,
            match_score=0.0,
            analysis_result=initial_metadata,
        )
    except SQLAlchemyError as exc:
        logger.exception("Failed to persist job description analysis record: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save job description for analysis.",
        ) from exc

    return JobDescriptionResponse(
        analysis_id=analysis.id,
        resume_id=analysis.resume_id,
        job_title=payload.job_title,
        company_name=payload.company_name,
        job_description_length=len(payload.job_description),
        status="pending_analysis",
        created_at=analysis.created_at,
    )


def _find_cached_analysis(
    db: Session,
    resume_id: int,
    job_description: str,
    job_title: Optional[str],
    company_name: Optional[str],
) -> Optional[tuple[Analysis, dict]]:
    """Return an existing completed Analysis matching the exact inputs, if available."""
    candidates = (
        db.query(Analysis)
        .filter(
            Analysis.resume_id == resume_id,
            Analysis.job_description == job_description,
        )
        .order_by(Analysis.created_at.desc())
        .all()
    )
    for record in candidates:
        try:
            stored = json.loads(record.analysis_result or "{}")
        except json.JSONDecodeError:
            continue
        if stored.get("status") == "pending_analysis" or "summary" not in stored:
            continue
        if stored.get("job_title") == job_title and stored.get("company_name") == company_name:
            return record, stored
    return None


def _build_full_response(
    analysis: Analysis,
    filename: str,
    job_title: Optional[str],
    company_name: Optional[str],
    ai_output: GeminiAnalysisOutput,
    match_score: int,
    score_label: str,
    score_breakdown: list[CategoryScoreBreakdown],
    cached: bool = False,
) -> FullAnalysisResponse:
    """Assemble the public FullAnalysisResponse schema."""
    matched_skills = ai_output.required_skills_matched + ai_output.preferred_skills_matched
    missing_skills = ai_output.required_skills_missing + ai_output.preferred_skills_missing
    insufficient_skills = (
        ai_output.required_skills_insufficient_evidence
        + ai_output.preferred_skills_insufficient_evidence
    )

    return FullAnalysisResponse(
        analysis_id=analysis.id,
        resume_id=analysis.resume_id,
        filename=filename,
        job_title=job_title,
        company_name=company_name,
        match_score=match_score,
        score_label=score_label,
        score_disclaimer=DEFAULT_SCORE_DISCLAIMER,
        score_breakdown=score_breakdown,
        summary=ai_output.summary,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        insufficient_evidence_skills=insufficient_skills,
        required_skills_matched=ai_output.required_skills_matched,
        required_skills_missing=ai_output.required_skills_missing,
        preferred_skills_matched=ai_output.preferred_skills_matched,
        preferred_skills_missing=ai_output.preferred_skills_missing,
        relevant_experience=ai_output.relevant_experience,
        projects_and_achievements=ai_output.projects_and_achievements,
        education_alignment=ai_output.education_alignment,
        strengths=ai_output.strengths,
        weaknesses=ai_output.weaknesses,
        recommendations=ai_output.recommendations,
        cached=cached,
        created_at=analysis.created_at,
    )


async def run_resume_analysis(
    db: Session,
    payload: JobDescriptionRequest,
) -> FullAnalysisResponse:
    """Execute the full resume analysis workflow, compute weighted score, and persist."""
    resume = _get_resume_or_404(db, payload.resume_id)

    if not resume.extracted_text or not resume.extracted_text.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The selected resume has no extracted text available for analysis.",
        )

    cached_match = _find_cached_analysis(
        db=db,
        resume_id=resume.id,
        job_description=payload.job_description,
        job_title=payload.job_title,
        company_name=payload.company_name,
    )
    if cached_match is not None:
        existing_record, stored_payload = cached_match
        validated = GeminiAnalysisOutput.model_validate(stored_payload)
        match_score, score_label, breakdown = calculate_weighted_score(validated)
        return _build_full_response(
            analysis=existing_record,
            filename=resume.filename,
            job_title=payload.job_title,
            company_name=payload.company_name,
            ai_output=validated,
            match_score=match_score,
            score_label=score_label,
            score_breakdown=breakdown,
            cached=True,
        )

    ai_output = await analyze_resume_with_gemini(
        resume_text=resume.extracted_text,
        job_description=payload.job_description,
        job_title=payload.job_title,
        company_name=payload.company_name,
    )

    # Always compute the final score deterministically on the backend
    match_score, score_label, breakdown = calculate_weighted_score(ai_output)

    serialized_result = json.dumps(
        {
            **ai_output.model_dump(),
            "job_title": payload.job_title,
            "company_name": payload.company_name,
            "score_label": score_label,
            "score_breakdown": [item.model_dump() for item in breakdown],
        }
    )

    analysis = Analysis(
        resume_id=resume.id,
        job_description=payload.job_description,
        match_score=float(match_score),
        analysis_result=serialized_result,
    )

    try:
        db.add(analysis)
        db.commit()
        db.refresh(analysis)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Failed to save completed analysis to SQLite: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Analysis succeeded, but saving the report to the database failed.",
        ) from exc

    return _build_full_response(
        analysis=analysis,
        filename=resume.filename,
        job_title=payload.job_title,
        company_name=payload.company_name,
        ai_output=ai_output,
        match_score=match_score,
        score_label=score_label,
        score_breakdown=breakdown,
        cached=False,
    )


def list_analysis_history(db: Session, limit: int = 50) -> list[AnalysisHistoryItem]:
    """Return recent analysis history items with resume filenames and match scores."""
    records = get_analysis_history(db=db, limit=limit)
    items: list[AnalysisHistoryItem] = []

    for record in records:
        try:
            stored = json.loads(record.analysis_result or "{}")
        except json.JSONDecodeError:
            stored = {}

        analysis_status = (
            "pending_analysis"
            if stored.get("status") == "pending_analysis" or "summary" not in stored
            else "completed"
        )
        items.append(
            AnalysisHistoryItem(
                analysis_id=record.id,
                resume_id=record.resume_id,
                filename=record.resume.filename if record.resume else "unknown",
                job_title=stored.get("job_title"),
                company_name=stored.get("company_name"),
                match_score=record.match_score,
                score_label=stored.get("score_label") or get_score_label(round(record.match_score)),
                status=analysis_status,
                created_at=record.created_at,
            )
        )
    return items


def get_analysis_detail(db: Session, analysis_id: int) -> FullAnalysisResponse:
    """Return the full analysis report for a given analysis_id, or raise 404."""
    record = get_analysis(db=db, analysis_id=analysis_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with id {analysis_id} not found.",
        )

    try:
        stored = json.loads(record.analysis_result or "{}")
    except json.JSONDecodeError:
        stored = {}

    filename = record.resume.filename if record.resume else "unknown"
    job_title = stored.get("job_title")
    company_name = stored.get("company_name")

    if stored.get("status") == "pending_analysis" or "summary" not in stored:
        return FullAnalysisResponse(
            analysis_id=record.id,
            resume_id=record.resume_id,
            filename=filename,
            job_title=job_title,
            company_name=company_name,
            match_score=0,
            score_label="Pending",
            score_disclaimer=DEFAULT_SCORE_DISCLAIMER,
            score_breakdown=[],
            summary="Analysis is pending and has not been evaluated by AI yet.",
            matched_skills=[],
            missing_skills=[],
            insufficient_evidence_skills=[],
            required_skills_matched=[],
            required_skills_missing=[],
            preferred_skills_matched=[],
            preferred_skills_missing=[],
            relevant_experience=[],
            projects_and_achievements=[],
            education_alignment="",
            strengths=[],
            weaknesses=[],
            recommendations=[],
            cached=False,
            created_at=record.created_at,
        )

    validated = GeminiAnalysisOutput.model_validate(stored)
    match_score, score_label, breakdown = calculate_weighted_score(validated)
    return _build_full_response(
        analysis=record,
        filename=filename,
        job_title=job_title,
        company_name=company_name,
        ai_output=validated,
        match_score=match_score,
        score_label=score_label,
        score_breakdown=breakdown,
        cached=False,
    )
