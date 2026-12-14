"""In-memory PDF analysis report generator using ReportLab."""

from io import BytesIO
from pathlib import Path
import re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.config import get_settings
from app.schemas.analysis import FullAnalysisResponse
from app.services.analysis_service import get_analysis_detail


class _NumberedCanvas(canvas.Canvas):
    """Canvas that renders 'Page X of Y' footers on every page."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_number(total_pages)
            super().showPage()
        super().save()

    def _draw_page_number(self, page_count: int) -> None:
        self.saveState()
        self.setFont("Helvetica", 8.5)
        self.setFillColor(colors.HexColor("#64748b"))
        self.drawRightString(
            letter[0] - 42,
            24,
            f"Page {self._pageNumber} of {page_count}",
        )
        self.restoreState()


def _safe_text(value: object) -> str:
    """Escape XML special characters so user/AI text never breaks ReportLab Paragraph."""
    text = "" if value is None else str(value)
    return escape(text).replace("\n", "<br/>")


def _safe_pdf_filename(filename: str) -> str:
    """Build a safe download filename for Content-Disposition."""
    stem = Path(filename).stem
    clean_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("._") or "resume"
    return f"{clean_stem}_analysis_report.pdf"


def generate_analysis_pdf_report(db: Session, analysis_id: int) -> tuple[str, bytes]:
    """Retrieve an analysis from SQLite and render an in-memory multi-page PDF report."""
    settings = get_settings()
    report: FullAnalysisResponse = get_analysis_detail(db=db, analysis_id=analysis_id)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        leftMargin=42,
        rightMargin=42,
        topMargin=42,
        bottomMargin=42,
        title=f"{settings.APP_NAME} - {report.filename}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "ReportTitle",
        parent=styles["Title"],
        fontSize=20,
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=4,
        alignment=0,
    )
    subtitle_style = ParagraphStyle(
        "ReportSubtitle",
        parent=styles["Normal"],
        fontSize=10,
        textColor=colors.HexColor("#475569"),
        spaceAfter=14,
    )
    heading_style = ParagraphStyle(
        "SectionHeading",
        parent=styles["Heading2"],
        fontSize=13,
        textColor=colors.HexColor("#1e3a8a"),
        spaceBefore=12,
        spaceAfter=6,
    )
    body_style = ParagraphStyle(
        "BodyCopy",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=14,
        textColor=colors.HexColor("#1e293b"),
    )
    table_cell_style = ParagraphStyle(
        "TableCell",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11.5,
        textColor=colors.HexColor("#1e293b"),
    )
    table_header_style = ParagraphStyle(
        "TableHeader",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=11.5,
        textColor=colors.white,
        fontName="Helvetica-Bold",
    )

    role_display = report.job_title or "General Evaluation"
    if report.company_name:
        role_display = f"{role_display} ({report.company_name})"
    date_display = report.created_at.strftime("%Y-%m-%d %H:%M UTC") if report.created_at else "N/A"

    story = [
        Paragraph(_safe_text(settings.APP_NAME), title_style),
        Paragraph("Resume &amp; Job Match Analysis Report", subtitle_style),
    ]

    meta_table = Table(
        [
            [
                Paragraph("<b>Resume Filename</b>", table_cell_style),
                Paragraph(_safe_text(report.filename), table_cell_style),
                Paragraph("<b>Analysis Date</b>", table_cell_style),
                Paragraph(_safe_text(date_display), table_cell_style),
            ],
            [
                Paragraph("<b>Target Job Title</b>", table_cell_style),
                Paragraph(_safe_text(role_display), table_cell_style),
                Paragraph("<b>Overall Match Score</b>", table_cell_style),
                Paragraph(
                    f"<b>{report.match_score}% ({_safe_text(report.score_label)})</b>",
                    table_cell_style,
                ),
            ],
        ],
        colWidths=[95, 175, 100, 158],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f8fafc")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.extend([meta_table, Spacer(1, 12)])

    story.append(Paragraph("Executive Summary", heading_style))
    story.append(Paragraph(_safe_text(report.summary or "No summary available."), body_style))

    story.append(Paragraph("Category-Wise Score Breakdown", heading_style))
    if report.score_breakdown:
        cat_rows = [
            [
                Paragraph("Category", table_header_style),
                Paragraph("Weight", table_header_style),
                Paragraph("Score", table_header_style),
                Paragraph("Points", table_header_style),
                Paragraph("Explanation", table_header_style),
            ]
        ]
        for item in report.score_breakdown:
            cat_rows.append(
                [
                    Paragraph(_safe_text(item.label), table_cell_style),
                    Paragraph(f"{round(item.weight * 100)}%", table_cell_style),
                    Paragraph(f"{item.score}/100", table_cell_style),
                    Paragraph(f"{item.weighted_points:.1f}", table_cell_style),
                    Paragraph(_safe_text(item.explanation), table_cell_style),
                ]
            )
        cat_table = Table(cat_rows, colWidths=[115, 45, 50, 48, 270], repeatRows=1)
        cat_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a8a")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(cat_table)
    else:
        story.append(Paragraph("Category breakdown is not available for pending analyses.", body_style))

    def _add_tag_block(heading: str, items: list[str], empty_msg: str) -> None:
        story.append(Paragraph(heading, heading_style))
        if items:
            story.append(Paragraph(_safe_text(", ".join(items)), body_style))
        else:
            story.append(Paragraph(_safe_text(empty_msg), body_style))

    def _add_bullet_block(heading: str, items: list[str], empty_msg: str) -> None:
        story.append(Paragraph(heading, heading_style))
        if not items:
            story.append(Paragraph(_safe_text(empty_msg), body_style))
            return
        for entry in items:
            story.append(Paragraph(f"&bull; {_safe_text(entry)}", body_style))
            story.append(Spacer(1, 3))

    _add_tag_block("Matched Skills", report.matched_skills, "No matched skills identified.")
    _add_tag_block("Missing Skills", report.missing_skills, "No missing skills identified.")
    if report.insufficient_evidence_skills:
        _add_tag_block(
            "Skills With Insufficient Evidence",
            report.insufficient_evidence_skills,
            "None.",
        )

    _add_bullet_block("Strengths", report.strengths, "No strengths recorded.")
    _add_bullet_block("Weaknesses", report.weaknesses, "No weaknesses recorded.")
    _add_bullet_block("Recommendations", report.recommendations, "No recommendations recorded.")

    story.append(Paragraph("Score Calculation Explanation", heading_style))
    formula_text = (
        "Overall Match Score = (0.40 x Technical Skills) + (0.25 x Relevant Experience) + "
        "(0.15 x Projects & Achievements) + (0.10 x Education) + (0.10 x Job-Related Keywords). "
        "Required skills carry 2x weight compared to preferred skills, and skills with limited "
        "evidence receive partial (40%) credit."
    )
    story.append(Paragraph(_safe_text(formula_text), body_style))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_safe_text(report.score_disclaimer), body_style))

    doc.build(story, canvasmaker=_NumberedCanvas)
    return _safe_pdf_filename(report.filename), buffer.getvalue()
