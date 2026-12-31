import csv
import io
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import Assessment
from app.services import score_guidance, score_map, totals

FONT_CANDIDATES = [
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    Path(r"C:\Windows\Fonts\arial.ttf"),
]
_FONT_NAME: str | None = None


def register_font() -> str:
    global _FONT_NAME
    if _FONT_NAME:
        return _FONT_NAME
    for path in FONT_CANDIDATES:
        if path.exists():
            pdfmetrics.registerFont(TTFont("EvalFont", str(path)))
            _FONT_NAME = "EvalFont"
            return _FONT_NAME
    _FONT_NAME = "Helvetica"
    return _FONT_NAME


def rubric_csv(rubric) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["criterion", "max_points", "band", "min_points", "max_band_points", "description"])
    for criterion in rubric.criteria:
        bands = sorted(criterion.bands, key=lambda band: band.max_points, reverse=True)
        for band in bands:
            writer.writerow(
                [
                    criterion.title,
                    criterion.max_points,
                    band.label,
                    band.min_points,
                    band.max_points,
                    band.description,
                ]
            )
    return buffer.getvalue()


def assessment_pdf(assessment: Assessment) -> bytes:
    font = register_font()
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "Body",
        parent=styles["Normal"],
        fontName=font,
        fontSize=10,
        leading=13,
        textColor=colors.HexColor("#1c1915"),
    )
    heading = ParagraphStyle(
        "Heading",
        parent=styles["Heading1"],
        fontName=font,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#1c1915"),
        spaceAfter=6,
    )
    small = ParagraphStyle(
        "Small",
        parent=body,
        fontSize=8,
        leading=11,
        textColor=colors.HexColor("#5c564c"),
    )

    student = assessment.submission.student
    result = totals(assessment)
    scores = score_map(assessment)
    story = [
        Paragraph("Assessment report", heading),
        Paragraph(escape(assessment.submission.title), body),
        Spacer(1, 4 * mm),
        Paragraph(f"Student: {escape(student.name)}", body),
        Paragraph(f"Matriculation number: {escape(student.matriculation_number)}", body),
        Paragraph(f"Programme: {escape(student.program or '—')}", body),
        Paragraph(f"Email: {escape(student.email or '—')}", body),
        Paragraph(f"Course: {escape(assessment.submission.course or '—')}", body),
        Paragraph(f"Submission type: {escape(assessment.submission.notes or 'Academic work')}", body),
        Paragraph(f"Rubric: {escape(assessment.rubric.name)}", body),
        Paragraph(f"Grader: {escape(assessment.grader.display_name)}", body),
        Spacer(1, 4 * mm),
    ]

    header = ["Criterion", "Awarded", "Band", "Comment"]
    data = [header]
    for criterion in assessment.rubric.criteria:
        score = scores.get(criterion.id)
        points = score.points if score else 0
        comment = score.comment if score else ""
        band = score_guidance(criterion, score)
        feedback = []
        if band:
            feedback.append(f"<b>Standardized guidance:</b> {escape(band.description)}")
        feedback.append(
            "<b>Teacher's additional feedback:</b> "
            + escape(comment or "No additional feedback provided.")
        )
        data.append(
            [
                Paragraph(
                    f"<b>{escape(criterion.category)}</b><br/>{escape(criterion.title)}"
                    f"<br/>max {criterion.max_points}",
                    small,
                ),
                Paragraph(str(points), body),
                Paragraph(escape(band.label if band else "—"), small),
                Paragraph("<br/><br/>".join(feedback), small),
            ]
        )

    table = Table(data, colWidths=[55 * mm, 22 * mm, 32 * mm, 68 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f6e6b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), font),
                ("FONTSIZE", (0, 0), (-1, 0), 9),
                ("BACKGROUND", (0, 1), (-1, -1), colors.HexColor("#fffdf8")),
                ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#e2d9c8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 4 * mm))
    story.append(
        Paragraph(
            f"Result: {result['percent']:.1f} / 100 points "
            f"(raw rubric score: {result['awarded']} / {result['maximum']})",
            body,
        )
    )
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph("Overall comment", body))
    story.append(Paragraph(escape(assessment.overall_comment or "—"), body))

    buffer = io.BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Assessment {assessment.id}",
    )
    document.build(story)
    return buffer.getvalue()


def escape(value: str) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
