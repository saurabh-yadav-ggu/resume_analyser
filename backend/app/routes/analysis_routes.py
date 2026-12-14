"""API routes for job descriptions, AI resume analysis, and analysis history."""

from typing import List

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.analysis import (
    AnalysisHistoryItem,
    FullAnalysisResponse,
    JobDescriptionRequest,
    JobDescriptionResponse,
)
from app.services.analysis_service import (
    get_analysis_detail,
    list_analysis_history,
    run_resume_analysis,
    submit_job_description,
)
from app.services.pdf_report_service import generate_analysis_pdf_report

router = APIRouter(prefix="/api", tags=["Analyses"])


@router.post(
    "/analyses/job-description",
    response_model=JobDescriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_job_description_analysis(
    payload: JobDescriptionRequest,
    db: Session = Depends(get_db),
) -> JobDescriptionResponse:
    """Attach a target job description to an uploaded resume and create a pending analysis."""
    return submit_job_description(db=db, payload=payload)


@router.post(
    "/analyze",
    response_model=FullAnalysisResponse,
    status_code=status.HTTP_201_CREATED,
)
async def analyze_resume(
    payload: JobDescriptionRequest,
    db: Session = Depends(get_db),
) -> FullAnalysisResponse:
    """Run full Gemini AI resume analysis, persist the report, and return the result."""
    return await run_resume_analysis(db=db, payload=payload)


@router.get("/analyses", response_model=List[AnalysisHistoryItem])
def get_analyses(db: Session = Depends(get_db)) -> List[AnalysisHistoryItem]:
    """Return analysis history ordered newest-first with filenames and match scores."""
    return list_analysis_history(db=db)


@router.get("/analyses/{analysis_id}", response_model=FullAnalysisResponse)
def get_analysis_by_id(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> FullAnalysisResponse:
    """Retrieve a full analysis report by ID."""
    return get_analysis_detail(db=db, analysis_id=analysis_id)


@router.get("/analyses/{analysis_id}/report")
def download_analysis_pdf_report(
    analysis_id: int,
    db: Session = Depends(get_db),
) -> Response:
    """Generate and return a downloadable in-memory PDF report for an analysis."""
    filename, pdf_bytes = generate_analysis_pdf_report(db=db, analysis_id=analysis_id)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
