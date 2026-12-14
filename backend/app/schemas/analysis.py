"""Pydantic schemas for resume upload, job descriptions, Gemini evidence, and scored reports."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

MAX_JOB_DESCRIPTION_LENGTH = 15000
DEFAULT_SCORE_DISCLAIMER = (
    "This match score is calculated by our transparent weighted rubric using AI-extracted evidence, "
    "not an actual Applicant Tracking System (ATS) score."
)


class ResumeUploadResponse(BaseModel):
    """Public response returned after uploading a resume (omits internal paths)."""

    resume_id: int
    filename: str
    status: str


class ResumeTextResponse(BaseModel):
    """Development-only response returning extracted resume text."""

    resume_id: int
    filename: str
    extracted_text: str
    character_count: int
    created_at: datetime


class JobDescriptionRequest(BaseModel):
    """Request payload for submitting a job description against an uploaded resume."""

    resume_id: int = Field(..., gt=0, description="ID of an existing uploaded resume.")
    job_title: Optional[str] = Field(default=None, max_length=150)
    company_name: Optional[str] = Field(default=None, max_length=150)
    job_description: str = Field(..., max_length=MAX_JOB_DESCRIPTION_LENGTH)

    @field_validator("job_title", "company_name", mode="before")
    @classmethod
    def normalize_optional_text(cls, value: Optional[str]) -> Optional[str]:
        """Strip whitespace from optional fields and convert blanks to None."""
        if value is None:
            return None
        cleaned = str(value).strip()
        return cleaned or None

    @field_validator("job_description")
    @classmethod
    def validate_job_description(cls, value: str) -> str:
        """Ensure job_description is non-empty and within the maximum allowed length."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("job_description cannot be empty or whitespace only.")
        if len(cleaned) < 20:
            raise ValueError("job_description must be at least 20 characters long.")
        if len(cleaned) > MAX_JOB_DESCRIPTION_LENGTH:
            raise ValueError(
                f"job_description cannot exceed {MAX_JOB_DESCRIPTION_LENGTH} characters."
            )
        return cleaned


class JobDescriptionResponse(BaseModel):
    """Structured response returned after registering a job description for analysis."""

    analysis_id: int
    resume_id: int
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    job_description_length: int
    status: str
    created_at: datetime


class GeminiAnalysisOutput(BaseModel):
    """Structured evidence and qualitative evaluation extracted by Google Gemini."""

    summary: str = Field(..., min_length=1)

    # Technical skills split by requirement priority
    required_skills_matched: List[str] = Field(default_factory=list)
    required_skills_missing: List[str] = Field(default_factory=list)
    required_skills_insufficient_evidence: List[str] = Field(default_factory=list)
    preferred_skills_matched: List[str] = Field(default_factory=list)
    preferred_skills_missing: List[str] = Field(default_factory=list)
    preferred_skills_insufficient_evidence: List[str] = Field(default_factory=list)

    # Experience, projects, education, and non-technical domain keywords
    relevant_experience: List[str] = Field(default_factory=list)
    experience_requirements_met_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    projects_and_achievements: List[str] = Field(default_factory=list)
    education_status: Literal["exceeds", "meets", "partial", "missing", "not_specified"] = "not_specified"
    education_alignment: str = Field(default="")
    job_keywords_matched: List[str] = Field(default_factory=list)
    job_keywords_missing: List[str] = Field(default_factory=list)

    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)


class CategoryScoreBreakdown(BaseModel):
    """Score, weight, weighted contribution, and explanation for one rubric category."""

    category: str
    label: str
    score: int = Field(..., ge=0, le=100)
    weight: float = Field(..., ge=0.0, le=1.0)
    weighted_points: float
    explanation: str


class FullAnalysisResponse(BaseModel):
    """Complete persisted resume analysis report returned by POST /api/analyze."""

    analysis_id: int
    resume_id: int
    filename: str
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    match_score: int
    score_label: str
    score_disclaimer: str
    score_breakdown: List[CategoryScoreBreakdown]
    summary: str
    matched_skills: List[str]
    missing_skills: List[str]
    insufficient_evidence_skills: List[str]
    required_skills_matched: List[str]
    required_skills_missing: List[str]
    preferred_skills_matched: List[str]
    preferred_skills_missing: List[str]
    relevant_experience: List[str]
    projects_and_achievements: List[str]
    education_alignment: str
    strengths: List[str]
    weaknesses: List[str]
    recommendations: List[str]
    cached: bool = False
    created_at: datetime


class ResumeListItem(BaseModel):
    """Public summary of an uploaded resume for GET /api/resumes."""

    resume_id: int
    filename: str
    character_count: int
    analysis_count: int
    created_at: datetime


class AnalysisHistoryItem(BaseModel):
    """Summary item for GET /api/analyses."""

    analysis_id: int
    resume_id: int
    filename: str
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    match_score: float
    score_label: str = "Moderate Match"
    status: str
    created_at: datetime


class DeleteResumeResponse(BaseModel):
    """Confirmation returned after deleting a resume and its analyses."""

    resume_id: int
    status: str
    message: str
