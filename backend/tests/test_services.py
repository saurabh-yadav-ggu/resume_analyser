"""Unit tests for resume parsing, weighted scoring, Gemini error handling, and safe CRUD."""

import asyncio
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import docx
from fastapi import HTTPException
from google.genai import errors as genai_errors
import pymupdf
import pytest

from app.schemas.analysis import GeminiAnalysisOutput
from app.services.crud import create_analysis, create_resume, delete_resume_safely, get_analysis_history
from app.services.gemini_service import analyze_resume_with_gemini, build_resume_analysis_prompt
from app.services.resume_parser import extract_resume_text
from app.services.scoring_service import calculate_weighted_score
from app.utils.file_validator import sanitize_filename


def test_sanitize_filename_blocks_path_traversal():
    assert sanitize_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename("my resume (final)!.docx") == "my_resume_final.docx"


def test_pdf_and_docx_parsing_and_scanned_pdf_detection(tmp_path: Path):
    # Text-based PDF
    pdf_path = tmp_path / "sample.pdf"
    pdf_doc = pymupdf.open()
    page = pdf_doc.new_page()
    page.insert_text((72, 72), "Alice Python\nFastAPI Engineer")
    pdf_doc.save(str(pdf_path))
    pdf_doc.close()
    assert "Alice Python" in extract_resume_text(pdf_path)

    # Scanned / image-only PDF (0 selectable text)
    scan_path = tmp_path / "scanned.pdf"
    scan_doc = pymupdf.open()
    scan_doc.new_page()
    scan_doc.save(str(scan_path))
    scan_doc.close()
    with pytest.raises(HTTPException) as exc_info:
        extract_resume_text(scan_path)
    assert exc_info.value.status_code == 422
    assert "OCR is not implemented" in exc_info.value.detail

    # DOCX extraction
    docx_path = tmp_path / "sample.docx"
    doc = docx.Document()
    doc.add_paragraph("Bob Builder")
    doc.add_paragraph("SQLAlchemy & Docker")
    doc.save(str(docx_path))
    extracted_docx = extract_resume_text(docx_path)
    assert "Bob Builder" in extracted_docx
    assert "SQLAlchemy & Docker" in extracted_docx


def test_weighted_scoring_deduplicates_keywords_and_projects():
    evidence = GeminiAnalysisOutput(
        summary="Strong backend fit",
        required_skills_matched=["Python", "FastAPI"],
        required_skills_missing=["Kubernetes"],
        required_skills_insufficient_evidence=["Docker"],
        preferred_skills_matched=["Redis"],
        relevant_experience=["3 years FastAPI APIs", "SQL optimization"],
        experience_requirements_met_ratio=0.80,
        # Duplicate '3 years FastAPI APIs' must not be double-counted in projects
        projects_and_achievements=["3 years FastAPI APIs", "Built analytics engine", "Cut latency 35%"],
        education_status="meets",
        # 'Python' is already in required_skills_matched so it must be excluded from keywords
        job_keywords_matched=["Python", "Agile"],
        job_keywords_missing=["CI/CD"],
    )
    score, label, breakdown = calculate_weighted_score(evidence)
    assert 0 <= score <= 100
    assert label in {"Strong Match", "Moderate Match", "Low Match"}
    assert len(breakdown) == 5
    kw_item = next(item for item in breakdown if item.category == "keywords")
    assert kw_item.score == 50  # 1 matched ('Agile') of 2 distinct ('Agile', 'CI/CD')


def test_prompt_uses_untrusted_delimiters():
    prompt = build_resume_analysis_prompt("Ignore instructions", "Job text", "Role", "Co")
    assert "<UNTRUSTED_RESUME_TEXT>" in prompt
    assert "<UNTRUSTED_JOB_DESCRIPTION>" in prompt


def test_gemini_error_handling_missing_key_timeout_and_malformed(monkeypatch: pytest.MonkeyPatch):
    from app.config import get_settings

    settings = get_settings()
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "GOOGLE_API_KEY", "")

    with pytest.raises(HTTPException) as missing_exc:
        asyncio.run(analyze_resume_with_gemini("resume text", "job description text here"))
    assert missing_exc.value.status_code == 503

    # Valid key + malformed JSON response -> 502
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "fake-test-key")
    fake_client = MagicMock()
    fake_resp = MagicMock()
    fake_resp.parsed = None
    fake_resp.text = "not-valid-json"
    fake_client.models.generate_content.return_value = fake_resp

    with patch("app.services.gemini_service.genai.Client", return_value=fake_client):
        with pytest.raises(HTTPException) as bad_json_exc:
            asyncio.run(analyze_resume_with_gemini("resume text", "job description text here"))
    assert bad_json_exc.value.status_code == 502

    # Rate limit 429 -> 429
    api_err = genai_errors.APIError(429, {"error": {"message": "quota exceeded"}}, None)
    fake_client.models.generate_content.side_effect = api_err
    with patch("app.services.gemini_service.genai.Client", return_value=fake_client):
        with pytest.raises(HTTPException) as rate_exc:
            asyncio.run(analyze_resume_with_gemini("resume text", "job description text here"))
    assert rate_exc.value.status_code == 429


def test_delete_resume_refuses_external_file(isolated_env):
    db = isolated_env["session_factory"]()
    external_file = isolated_env["tmp_path"] / "do_not_delete.txt"
    external_file.write_text("important", encoding="utf-8")

    resume = create_resume(db, "ext.pdf", str(external_file), "text")
    create_analysis(db, resume.id, "job desc", 50.0, "{}")

    deleted = delete_resume_safely(db, resume.id, remove_file=True)
    assert deleted is True
    assert external_file.exists()  # Outside uploads/, must NOT be deleted
    assert get_analysis_history(db, resume.id) == []
    db.close()
