"""PDF export of a :class:`ReportDocument` using ReportLab (vector text + tables)."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image,
    KeepTogether,
    LongTable,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from config.settings import APP_NAME, APP_VERSION
from reports.csv_export import format_cell

NAVY = colors.HexColor("#12324f")
ACCENT = colors.HexColor("#0b6bcb")
TEXT = colors.HexColor("#1c2733")
MUTED = colors.HexColor("#5d6f82")
ROW_ALT = colors.HexColor("#eef3f9")
BORDER = colors.HexColor("#c5d2e0")
HEADER_BG = colors.HexColor("#1f3a5f")

PROVENANCE_COLORS = {
    "MEASURED": colors.HexColor("#0b6bcb"),
    "CALCULATED": colors.HexColor("#9a6400"),
    "AI-PREDICTED": colors.HexColor("#0b7d55"),
    "SIMULATED": colors.HexColor("#6a3fc0"),
    "NOT AVAILABLE": colors.HexColor("#b3261e"),
    "DATASET": colors.HexColor("#4a5b6d"),
    "MIXED": colors.HexColor("#4a5b6d"),
}


def _provenance_color(text: str) -> colors.Color:
    upper = text.upper()
    for key, color in PROVENANCE_COLORS.items():
        if key in upper:
            return color
    return colors.HexColor("#4a5b6d")


def _styles() -> dict[str, ParagraphStyle]:
    base_font = "Helvetica"
    return {
        "title": ParagraphStyle("ReportTitle", fontName="Helvetica-Bold", fontSize=20, leading=24, textColor=NAVY, spaceAfter=2),
        "subtitle": ParagraphStyle("ReportSubtitle", fontName=base_font, fontSize=10, leading=13, textColor=MUTED, spaceAfter=6),
        "meta": ParagraphStyle("ReportMeta", fontName=base_font, fontSize=8.5, leading=11, textColor=TEXT),
        "h1": ParagraphStyle("H1", fontName="Helvetica-Bold", fontSize=13.5, leading=17, textColor=NAVY, spaceBefore=10, spaceAfter=3),
        "h2": ParagraphStyle("H2", fontName="Helvetica-Bold", fontSize=9.2, leading=12, textColor=ACCENT, spaceBefore=6, spaceAfter=2),
        "body": ParagraphStyle("Body", fontName=base_font, fontSize=8.8, leading=12.2, textColor=TEXT, spaceAfter=4),
        "note": ParagraphStyle("Note", fontName="Helvetica-Oblique", fontSize=8, leading=10.5, textColor=MUTED, spaceAfter=2),
        "prov": ParagraphStyle("Prov", fontName="Helvetica-Bold", fontSize=7.6, leading=10, textColor=MUTED, spaceAfter=4),
        "cell": ParagraphStyle("Cell", fontName=base_font, fontSize=7.2, leading=9.0, textColor=TEXT),
        "cell_head": ParagraphStyle("CellHead", fontName="Helvetica-Bold", fontSize=7.2, leading=9.0, textColor=colors.white),
        "legend_tag": ParagraphStyle("LegendTag", fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=NAVY),
    }


def _footer_factory(doc_title: str):
    def footer(canvas, document):
        canvas.saveState()
        width, _ = landscape(A4)
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(document.leftMargin, 24, width - document.rightMargin, 24)
        canvas.setFont("Helvetica", 7.2)
        canvas.setFillColor(MUTED)
        canvas.drawString(document.leftMargin, 15, f"{APP_NAME} v{APP_VERSION} - {doc_title} - provenance-tagged report")
        canvas.drawRightString(width - document.rightMargin, 15, f"Page {document.page}")
        canvas.restoreState()
    return footer


def _column_widths(columns: list[str], rows: list[list[Any]], total: float, font_size: float = 7.2) -> list[float]:
    weights: list[float] = []
    n = len(columns)
    for j, col in enumerate(columns):
        lengths = [len(str(col))]
        for row in rows[:200]:
            value = row[j] if j < len(row) else None
            text = format_cell(value)
            lengths.append(min(len(text), 44))
        body = sorted(lengths[1:]) or [8]
        p90 = body[int(0.9 * (len(body) - 1))]
        w = max(5.0, min(34.0, max(len(str(col)) * 0.9, p90) + 1.5))
        weights.append(w ** 0.85)
    total_weight = sum(weights) or 1.0
    widths = [total * w / total_weight for w in weights]
    return widths


def _build_table(table, styles: dict[str, ParagraphStyle], total_width: float) -> LongTable:
    ncols = max(len(table.columns), 1)
    head = [Paragraph(escape(str(c)), styles["cell_head"]) for c in table.columns]
    body: list[list[Any]] = [head]
    for row in table.rows:
        cells = []
        for j in range(ncols):
            value = row[j] if j < len(row) else None
            text = escape(format_cell(value)).replace("\n", "<br/>")
            cells.append(Paragraph(text, styles["cell"]))
        body.append(cells)
    if not table.rows:
        body.append([Paragraph("No rows available (NOT AVAILABLE)", styles["cell"])] + [Paragraph("", styles["cell"]) for _ in range(ncols - 1)])
    widths = _column_widths(table.columns, table.rows, total_width)
    t = LongTable(body, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), HEADER_BG),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.35, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 2.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
    ]
    if len(body) > 1:
        style.append(("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ROW_ALT]))
    t.setStyle(TableStyle(style))
    return t


def build_pdf_report(doc, path: str | Path) -> Path:
    """Render ``doc`` to a PDF file at ``path`` and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    page_size = landscape(A4)
    margin = 14 * mm
    pdf = SimpleDocTemplate(
        str(path), pagesize=page_size,
        leftMargin=margin, rightMargin=margin, topMargin=12 * mm, bottomMargin=14 * mm,
        title=doc.title, author=doc.author, subject=doc.subtitle, creator=f"{APP_NAME} {APP_VERSION}",
    )
    styles = _styles()
    total_width = page_size[0] - 2 * margin
    story: list[Any] = []

    # ---- cover block --------------------------------------------------------
    header = Table(
        [[Paragraph(escape(doc.title), styles["title"])],
         [Paragraph(escape(doc.subtitle), styles["subtitle"])]],
        colWidths=[total_width],
    )
    header.setStyle(TableStyle([
        ("LINEBELOW", (0, -1), (-1, -1), 1.4, ACCENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
    ]))
    story.append(header)
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"<b>Generated:</b> {escape(doc.generated_at)} &nbsp;&nbsp; <b>Author:</b> {escape(doc.author)} &nbsp;&nbsp; "
        f"<b>Application:</b> {APP_NAME} v{APP_VERSION}", styles["meta"]))
    if doc.notes:
        story.append(Paragraph(f"<b>Notes:</b> {escape(doc.notes)}", styles["meta"]))
    story.append(Spacer(1, 4))

    # provenance legend chips
    legend_cells = []
    for tag, meaning in doc.legend:
        legend_cells.append(Paragraph(f"<b>{escape(tag)}</b> - {escape(meaning)}", styles["meta"]))
    legend = Table([[c] for c in legend_cells], colWidths=[total_width])
    legend.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f2f6fa")),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 1.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2),
    ]))
    story.append(legend)
    story.append(Spacer(1, 6))

    # ---- sections -----------------------------------------------------------
    for idx, section in enumerate(doc.sections):
        if idx > 0:
            story.append(Spacer(1, 8))
        heading = Table(
            [[Paragraph(escape(section.heading), styles["h1"]),
              Paragraph(f'<font color="#{_provenance_color(section.provenance).hexval()[2:]}"><b>{escape(section.provenance)}</b></font>', styles["prov"])]],
            colWidths=[total_width * 0.62, total_width * 0.38],
        )
        heading.setStyle(TableStyle([
            ("ALIGN", (1, 0), (1, 0), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ("LINEBELOW", (0, 0), (-1, 0), 0.7, BORDER),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(KeepTogether([heading, Spacer(1, 3)]))
        for paragraph in section.paragraphs:
            story.append(Paragraph(escape(paragraph), styles["body"]))
        for table in section.tables:
            story.append(Paragraph(f"{escape(table.title)} &nbsp; <font color='#5d6f82'>[{escape(table.provenance)}]</font>", styles["h2"]))
            story.append(_build_table(table, styles, total_width))
            story.append(Spacer(1, 5))
        for image_path in section.images:
            try:
                from PIL import Image as PILImage  # Pillow ships with reportlab

                with PILImage.open(image_path) as im:
                    iw, ih = im.size
                width = min(total_width, 250 * mm)
                height = width * ih / max(iw, 1)
                max_height = 150 * mm
                if height > max_height:
                    width *= max_height / height
                    height = max_height
                story.append(Image(str(image_path), width=width, height=height))
                story.append(Spacer(1, 6))
            except Exception:  # noqa: BLE001
                story.append(Paragraph(f"[figure could not be embedded: {escape(Path(image_path).name)}]", styles["note"]))
        for note in section.notes:
            story.append(Paragraph(f"Note: {escape(note)}", styles["note"]))

    pdf.build(story, onFirstPage=_footer_factory(doc.title), onLaterPages=_footer_factory(doc.title))
    return path
