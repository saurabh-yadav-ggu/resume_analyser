"""Deterministic weighted resume-job match scoring service."""

from typing import Dict, List, Optional, Tuple

from app.config import get_settings
from app.schemas.analysis import CategoryScoreBreakdown, GeminiAnalysisOutput

PARTIAL_EVIDENCE_CREDIT = 0.40
REQUIRED_SKILL_WEIGHT = 2.0
PREFERRED_SKILL_WEIGHT = 1.0


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    """Deduplicate strings case-insensitively while preserving order."""
    seen: set[str] = set()
    result: List[str] = []
    for raw in items:
        cleaned = raw.strip()
        key = cleaned.lower()
        if cleaned and key not in seen:
            seen.add(key)
            result.append(cleaned)
    return result


def get_score_label(score: int) -> str:
    """Return human-readable match interpretation label."""
    if score >= 75:
        return "Strong Match"
    if score >= 50:
        return "Moderate Match"
    return "Low Match"


def _score_technical_skills(evidence: GeminiAnalysisOutput) -> Tuple[int, str]:
    """Score technical skills distinguishing required vs preferred and missing vs partial."""
    req_matched = _dedupe_preserve_order(evidence.required_skills_matched)
    req_partial = _dedupe_preserve_order(evidence.required_skills_insufficient_evidence)
    req_missing = _dedupe_preserve_order(evidence.required_skills_missing)

    pref_matched = _dedupe_preserve_order(evidence.preferred_skills_matched)
    pref_partial = _dedupe_preserve_order(evidence.preferred_skills_insufficient_evidence)
    pref_missing = _dedupe_preserve_order(evidence.preferred_skills_missing)

    total_possible = (
        REQUIRED_SKILL_WEIGHT * (len(req_matched) + len(req_partial) + len(req_missing))
        + PREFERRED_SKILL_WEIGHT * (len(pref_matched) + len(pref_partial) + len(pref_missing))
    )

    if total_possible == 0:
        return 50, "No explicit technical skills were extracted from the job description."

    earned = (
        REQUIRED_SKILL_WEIGHT * (len(req_matched) + PARTIAL_EVIDENCE_CREDIT * len(req_partial))
        + PREFERRED_SKILL_WEIGHT * (len(pref_matched) + PARTIAL_EVIDENCE_CREDIT * len(pref_partial))
    )
    score = round((earned / total_possible) * 100)

    explanation = (
        f"Matched {len(req_matched)} required and {len(pref_matched)} preferred skills; "
        f"{len(req_partial) + len(pref_partial)} skills have limited evidence; "
        f"{len(req_missing)} required and {len(pref_missing)} preferred skills are missing."
    )
    return score, explanation


def _score_relevant_experience(evidence: GeminiAnalysisOutput) -> Tuple[int, str]:
    """Score relevant work experience using matched requirement ratio and concrete items."""
    ratio = max(0.0, min(1.0, evidence.experience_requirements_met_ratio))
    exp_items = _dedupe_preserve_order(evidence.relevant_experience)

    # Combine requirement alignment ratio (75%) with concrete experience breadth (25%, capped at 4 items)
    breadth_score = min(1.0, len(exp_items) / 4.0)
    score = round((0.75 * ratio + 0.25 * breadth_score) * 100)

    explanation = (
        f"Identified {len(exp_items)} relevant experience highlight(s) with "
        f"{round(ratio * 100)}% of stated experience requirements evidenced."
    )
    return score, explanation


def _score_projects_and_achievements(evidence: GeminiAnalysisOutput) -> Tuple[int, str]:
    """Score distinct projects and measurable achievements without double-counting work roles."""
    exp_keys = {item.strip().lower() for item in evidence.relevant_experience}
    distinct_projects = [
        item for item in _dedupe_preserve_order(evidence.projects_and_achievements)
        if item.lower() not in exp_keys
    ]

    # Up to 4 distinct projects/achievements earn full category credit
    count = len(distinct_projects)
    score = min(100, count * 25)

    explanation = (
        f"Found {count} distinct project(s) or measurable achievement(s) beyond general role descriptions."
        if count
        else "No distinct projects or measurable achievements were identified."
    )
    return score, explanation


def _score_education(evidence: GeminiAnalysisOutput) -> Tuple[int, str]:
    """Score education and qualification alignment."""
    mapping = {
        "exceeds": 100,
        "meets": 90,
        "not_specified": 80,
        "partial": 60,
        "missing": 20,
    }
    score = mapping.get(evidence.education_status, 70)
    note = evidence.education_alignment.strip() or f"Education status evaluated as '{evidence.education_status}'."
    return score, note


def _score_keywords(evidence: GeminiAnalysisOutput) -> Tuple[int, str]:
    """Score non-technical job keywords after removing any skills already counted."""
    counted_skills = {
        s.strip().lower()
        for s in (
            evidence.required_skills_matched
            + evidence.required_skills_missing
            + evidence.required_skills_insufficient_evidence
            + evidence.preferred_skills_matched
            + evidence.preferred_skills_missing
            + evidence.preferred_skills_insufficient_evidence
        )
    }

    matched_kw = [
        kw for kw in _dedupe_preserve_order(evidence.job_keywords_matched)
        if kw.lower() not in counted_skills
    ]
    missing_kw = [
        kw for kw in _dedupe_preserve_order(evidence.job_keywords_missing)
        if kw.lower() not in counted_skills
    ]

    total = len(matched_kw) + len(missing_kw)
    if total == 0:
        return 75, "No additional non-technical job keywords were distinct from technical skills."

    score = round((len(matched_kw) / total) * 100)
    explanation = (
        f"Matched {len(matched_kw)} of {total} distinct domain/role keywords "
        "(excluding technical skills to avoid double-counting)."
    )
    return score, explanation


def calculate_weighted_score(
    evidence: GeminiAnalysisOutput,
    weights_override: Optional[Dict[str, float]] = None,
) -> Tuple[int, str, List[CategoryScoreBreakdown]]:
    """Calculate the transparent weighted overall score and category breakdown."""
    weights = weights_override or get_settings().score_weights

    categories = [
        ("technical_skills", "Technical Skills", *_score_technical_skills(evidence)),
        ("relevant_experience", "Relevant Experience", *_score_relevant_experience(evidence)),
        ("projects_achievements", "Projects & Achievements", *_score_projects_and_achievements(evidence)),
        ("education", "Education & Qualifications", *_score_education(evidence)),
        ("keywords", "Job-Related Keywords", *_score_keywords(evidence)),
    ]

    breakdown: List[CategoryScoreBreakdown] = []
    total_weighted = 0.0

    for key, label, cat_score, explanation in categories:
        weight = float(weights.get(key, 0.0))
        weighted_points = round(cat_score * weight, 2)
        total_weighted += cat_score * weight
        breakdown.append(
            CategoryScoreBreakdown(
                category=key,
                label=label,
                score=cat_score,
                weight=weight,
                weighted_points=weighted_points,
                explanation=explanation,
            )
        )

    overall_score = max(0, min(100, round(total_weighted)))
    return overall_score, get_score_label(overall_score), breakdown
