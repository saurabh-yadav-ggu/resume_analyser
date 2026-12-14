# AI Resume Analyzer

A full-stack AI Resume Analyzer built with **FastAPI**, **SQLAlchemy 2.0**, **SQLite**, **Google Gemini (`google-genai`)**, **PyMuPDF**, **python-docx**, **ReportLab**, and a **HTML5 / CSS3 / Vanilla JavaScript** frontend.

## Features

- **Secure Resume Upload**: Accepts text-based PDF and DOCX files (max 5 MB), validates both extensions and binary headers/ZIP structure, and stores files with UUID-prefixed sanitized names.
- **Text Extraction**: Uses `pymupdf` (PDF) and `python-docx` (DOCX), detects scanned/image-only PDFs with a clear error (OCR not included in MVP).
- **Gemini AI Evidence Extraction**: Evaluates resumes against target job descriptions with prompt-injection delimiters (`<UNTRUSTED_RESUME_TEXT>`, `<UNTRUSTED_JOB_DESCRIPTION>`) and strict Pydantic validation.
- **Transparent Weighted Match Score**: Deterministic backend scoring rubric:
  - Technical Skills: **40%** (Required skills `2x`, Preferred skills `1x`, Insufficient evidence `0.4x`)
  - Relevant Experience: **25%**
  - Projects & Achievements: **15%**
  - Education & Qualifications: **10%**
  - Job-Related Keywords: **10%** (deduplicated against technical skills)
- **Analysis History & Safe Deletion**: Browse past analyses and safely delete resumes, cascading database records and removing only files inside `backend/uploads/`.
- **Downloadable PDF Reports**: In-memory multi-page ReportLab PDF reports with `Page X of Y` footers and XML-escaped text.

## Setup & Running Locally (Fresh Installation)

1. **Create and activate a Python virtual environment** in `backend/`:
   ```powershell
   cd backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
2. **Install dependencies:**
   ```powershell
   pip install -r requirements.txt
   ```
3. **Configure environment variables:**
   Copy `backend/.env.example` to `backend/.env` and set your `GEMINI_API_KEY`:
   ```powershell
   Copy-Item .env.example .env
   ```
4. **Run the FastAPI backend** (from `backend/`):
   ```powershell
   uvicorn app.main:app --reload
   ```
   - Health check: `http://127.0.0.1:8000/`
   - Swagger UI: `http://127.0.0.1:8000/docs`
5. **Run the frontend** (in a second terminal, from `frontend/`):
   ```powershell
   cd frontend
   python -m http.server 5500
   ```
   Open `http://127.0.0.1:5500` in your browser.

## Running Tests

From `backend/`:

```powershell
pytest -v
```
