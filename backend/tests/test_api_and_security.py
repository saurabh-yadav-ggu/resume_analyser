"""End-to-end API, security, and PDF report tests using FastAPI TestClient."""

from io import BytesIO
from unittest.mock import AsyncMock, patch

import docx
from fastapi import HTTPException
import pymupdf
import pytest

from app.config import get_settings
from app.schemas.analysis import GeminiAnalysisOutput


def _make_pdf_bytes(text: str = "Jane Doe\nPython FastAPI SQLAlchemy") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _make_docx_bytes(text: str = "Jane Doe\nPython FastAPI") -> bytes:
    doc = docx.Document()
    doc.add_paragraph(text)
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_health_endpoint(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_upload_validation_and_debug_text_guard(client, monkeypatch: pytest.MonkeyPatch):
    # Valid PDF
    r_pdf = client.post(
        "/api/resumes/upload",
        files={"file": ("../../evil.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    assert r_pdf.status_code == 201
    body = r_pdf.json()
    assert body["filename"] == "evil.pdf"
    assert "file_path" not in body

    # Dev text endpoint works when DEBUG=True, blocked when DEBUG=False
    settings = get_settings()
    monkeypatch.setattr(settings, "DEBUG", True)
    assert client.get(f"/api/resumes/{body['resume_id']}/text").status_code == 200
    monkeypatch.setattr(settings, "DEBUG", False)
    assert client.get(f"/api/resumes/{body['resume_id']}/text").status_code == 403

    # Valid DOCX
    r_docx = client.post(
        "/api/resumes/upload",
        files={
            "file": (
                "cv.docx",
                _make_docx_bytes(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert r_docx.status_code == 201

    # Invalid uploads
    assert client.post("/api/resumes/upload", files={"file": ("empty.pdf", b"", "application/pdf")}).status_code == 400
    assert client.post("/api/resumes/upload", files={"file": ("note.txt", b"hi", "text/plain")}).status_code == 415
    assert client.post("/api/resumes/upload", files={"file": ("spoof.pdf", b"not-a-pdf", "application/pdf")}).status_code == 400
    big_payload = b"%PDF-" + b"0" * (5 * 1024 * 1024 + 10)
    assert client.post("/api/resumes/upload", files={"file": ("big.pdf", big_payload, "application/pdf")}).status_code == 413


def test_full_analysis_history_pdf_report_and_deletion(client):
    up = client.post(
        "/api/resumes/upload",
        files={"file": ("candidate.pdf", _make_pdf_bytes(), "application/pdf")},
    )
    resume_id = up.json()["resume_id"]

    # Job description validation
    assert client.post(
        "/api/analyses/job-description",
        json={"resume_id": resume_id, "job_description": "   "},
    ).status_code == 422
    assert client.post(
        "/api/analyses/job-description",
        json={"resume_id": 999999, "job_description": "Valid job description over twenty chars."},
    ).status_code == 404

    fake_ai = GeminiAnalysisOutput(
        summary="Strong <Python> & FastAPI candidate.",
        required_skills_matched=["Python", "FastAPI"],
        required_skills_missing=["Docker"],
        preferred_skills_matched=["SQLAlchemy"],
        relevant_experience=["Built FastAPI services"],
        experience_requirements_met_ratio=0.85,
        projects_and_achievements=["Resume Analyzer"],
        education_status="meets",
        education_alignment="B.S. Computer Science",
        job_keywords_matched=["REST"],
        job_keywords_missing=["CI/CD"],
        strengths=["Clean API design & <testing>"],
        weaknesses=["No Docker listed"],
        recommendations=["Add Docker containerization"],
    )

    payload = {
        "resume_id": resume_id,
        "job_title": "Backend <Python> & API Engineer",
        "company_name": "Acme & Co",
        "job_description": "Looking for a Python FastAPI developer with SQLAlchemy and Docker.",
    }

    mock_ai = AsyncMock(return_value=fake_ai)
    with patch("app.services.analysis_service.analyze_resume_with_gemini", mock_ai):
        res1 = client.post("/api/analyze", json=payload)
        res2 = client.post("/api/analyze", json=payload)

    assert res1.status_code == 201
    assert res1.json()["cached"] is False
    assert res2.status_code == 201
    assert res2.json()["cached"] is True
    assert mock_ai.call_count == 1

    analysis_id = res1.json()["analysis_id"]

    # Failed AI call must not save a broken record
    with patch(
        "app.services.analysis_service.analyze_resume_with_gemini",
        AsyncMock(side_effect=HTTPException(status_code=502, detail="AI error")),
    ):
        fail_res = client.post(
            "/api/analyze",
            json={
                "resume_id": resume_id,
                "job_description": "Another distinct job description for Go and Kubernetes.",
            },
        )
    assert fail_res.status_code == 502

    # History & detail endpoints
    resumes_list = client.get("/api/resumes")
    assert resumes_list.status_code == 200
    assert len(resumes_list.json()) == 1

    analyses_list = client.get("/api/analyses")
    assert analyses_list.status_code == 200
    assert len(analyses_list.json()) == 1

    detail = client.get(f"/api/analyses/{analysis_id}")
    assert detail.status_code == 200
    assert detail.json()["filename"] == "candidate.pdf"
    assert client.get("/api/analyses/999999").status_code == 404

    # PDF report download
    pdf_resp = client.get(f"/api/analyses/{analysis_id}/report")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert pdf_resp.content.startswith(b"%PDF-")
    assert client.get("/api/analyses/999999/report").status_code == 404

    # Delete resume cascades analyses & removes file
    del_resp = client.delete(f"/api/resumes/{resume_id}")
    assert del_resp.status_code == 200
    assert client.get(f"/api/analyses/{analysis_id}").status_code == 404
    assert client.delete(f"/api/resumes/{resume_id}").status_code == 404
