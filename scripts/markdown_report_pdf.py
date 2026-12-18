"""Render a Markdown report (headings, paragraphs, lists, tables, code) to PDF.

Usage:
    python scripts/markdown_report_pdf.py docs/VALIDATION_REPORT.md output/AERO-TWIN-AI_Validation_Report.pdf

Uses reportlab with Windows TrueType fonts when available so symbols such as
≤, ≥, ² and ★ render correctly.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_DIR = PROJECT_ROOT / "output"

FONT_DIR = Path(r"C:\Windows\Fonts")
FONT_FILES = {
    "Body": (FONT_DIR / "segoeui.ttf", FONT_DIR / "segoeuib.ttf"),
    "Mono": (FONT_DIR / "consola.ttf", FONT_DIR / "consolab.ttf"),
}
FALLBACK = {"Body": ("Helvetica", "Helvetica-Bold"), "Mono": ("Courier", "Courier-Bold")}


def register_fonts() -> dict[str, tuple[str, str]]:
    families: dict[str, tuple[str, str]] = {}
    for family, (regular, bold) in FONT_FILES.items():
        try:
            if regular.exists() and bold.exists():
                pdfmetrics.registerFont(TTFont(f"{family}-Regular", str(regular)))
                pdfmetrics.registerFont(TTFont(f"{family}-Bold", str(bold)))
                pdfmetrics.registerFontFamily(
                    family, normal=f"{family}-Regular", bold=f"{family}-Bold",
                    italic=f"{family}-Regular", boldItalic=f"{family}-Bold",
                )
                families[family] = (f"{family}-Regular", f"{family}-Bold")
            else:
                families[family] = FALLBACK[family]
        except Exception:  # noqa: BLE001
            families[family] = FALLBACK[family]
    return families


def make_styles(families: dict[str, tuple[str, str]]) -> dict[str, ParagraphStyle]:
    body, bold = families["Body"]
    mono, _mono_bold = families["Mono"]
    return {
        "title": ParagraphStyle("title", fontName=bold, fontSize=24, leading=29, textColor=colors.HexColor("#0f2a43"), spaceAfter=4),
        "subtitle": ParagraphStyle("subtitle", fontName=body, fontSize=11, leading=15, textColor=colors.HexColor("#6b7c93"), spaceAfter=18),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=18, leading=22, textColor=colors.HexColor("#0f2a43"), spaceBefore=10, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=13, leading=17, textColor=colors.HexColor("#0d9488"), spaceBefore=12, spaceAfter=5, keepWithNext=True),
        "h3": ParagraphStyle("h3", fontName=bold, fontSize=11, leading=14, textColor=colors.HexColor("#17263a"), spaceBefore=8, spaceAfter=4, keepWithNext=True),
        "body": ParagraphStyle("body", fontName=body, fontSize=9.5, leading=13.5, textColor=colors.HexColor("#17263a"), spaceAfter=5),
        "bullet": ParagraphStyle("bullet", fontName=body, fontSize=9.5, leading=13.5, leftIndent=12, bulletIndent=2, spaceAfter=2),
        "code": ParagraphStyle("code", fontName=mono, fontSize=8, leading=10.5, backColor=colors.HexColor("#f6f8fb"),
                               borderColor=colors.HexColor("#dfe6ee"), borderWidth=0.5, borderPadding=5, spaceBefore=4, spaceAfter=8),
        "cell": ParagraphStyle("cell", fontName=body, fontSize=7.8, leading=9.8),
        "cell_head": ParagraphStyle("cell_head", fontName=bold, fontSize=7.8, leading=9.8, textColor=colors.HexColor("#0f2a43")),
    }


def inline(text: str, families: dict[str, tuple[str, str]]) -> str:
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    mono = families["Mono"][0]
    text = re.sub(r"`([^`]+)`", lambda m: f'<font face="{mono}" size="8.2">{m.group(1)}</font>', text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return text


def parse_table(lines: list[str], styles: dict[str, ParagraphStyle], families: dict[str, tuple[str, str]], width: float) -> Table:
    rows: list[list[str]] = []
    for line in lines:
        stripped = line.strip()
        if re.fullmatch(r"\|[\s:|-]+\|", stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        rows.append(cells)
    n_cols = max(len(r) for r in rows) if rows else 0
    rows = [r + [""] * (n_cols - len(r)) for r in rows]
    data = []
    for i, row in enumerate(rows):
        style = styles["cell_head"] if i == 0 else styles["cell"]
        data.append([Paragraph(inline(cell, families), style) for cell in row])
    # column widths proportional to the longest text per column, clamped
    weights = []
    for j in range(n_cols):
        longest = max(len(r[j]) for r in rows) if rows else 1
        weights.append(min(max(longest, 4), 45))
    total = sum(weights) or 1
    widths = [max(14 * mm, width * w / total) for w in weights]
    scale = width / sum(widths)
    widths = [w * scale for w in widths]
    table = Table(data, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f8")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#0f2a43")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d5dee8")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#fafbfd")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5),
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    return table


def markdown_to_story(markdown: str, styles: dict[str, ParagraphStyle], families: dict[str, tuple[str, str]], width: float) -> list:
    story: list = []
    lines = markdown.splitlines()
    i = 0
    first_heading = True
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            code: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            story.append(Preformatted("\n".join(code), styles["code"]))
            continue
        if stripped.startswith("|"):
            block: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                block.append(lines[i])
                i += 1
            story.append(Spacer(1, 3))
            story.append(parse_table(block, styles, families, width))
            story.append(Spacer(1, 8))
            continue
        match = re.match(r"^(#{1,3})\s+(.*)$", stripped)
        if match:
            level = len(match.group(1))
            text = inline(match.group(2), families)
            if level == 1 and first_heading:
                story.append(Paragraph(text, styles["title"]))
                story.append(Paragraph("AERO-TWIN AI 1.0.0 · Universal Turbofan Engine Digital Twin, AI Predictive Maintenance and Real-Time Performance Monitoring", styles["subtitle"]))
                first_heading = False
            else:
                story.append(Paragraph(text, styles[f"h{level}"]))
            i += 1
            continue
        if stripped.startswith("- "):
            while i < len(lines) and lines[i].strip().startswith("- "):
                story.append(Paragraph(inline(lines[i].strip()[2:], families), styles["bullet"], bulletText="•"))
                i += 1
            continue
        # paragraph: gather until blank line / block start
        paragraph: list[str] = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,3}\s|\||- |```)", lines[i].strip()):
            paragraph.append(lines[i].strip())
            i += 1
        story.append(Paragraph(inline(" ".join(paragraph), families), styles["body"]))
    return story


def page_footer(canvas, doc) -> None:
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#6b7c93"))
    canvas.drawString(20 * mm, 12 * mm, "AERO-TWIN AI 1.0.0 · Validation Report")
    canvas.drawRightString(A4[0] - 20 * mm, 12 * mm, f"Page {doc.page}")
    canvas.setStrokeColor(colors.HexColor("#dfe6ee"))
    canvas.setLineWidth(0.5)
    canvas.line(20 * mm, 15 * mm, A4[0] - 20 * mm, 15 * mm)
    canvas.restoreState()


def render(markdown_path: Path, pdf_path: Path) -> Path:
    text = markdown_path.read_text(encoding="utf-8")
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    families = register_fonts()
    styles = make_styles(families)
    doc = BaseDocTemplate(
        str(pdf_path), pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm, topMargin=18 * mm, bottomMargin=20 * mm,
        title="AERO-TWIN AI Validation Report", author="AERO-TWIN Engineering",
        subject="Validation report of the AERO-TWIN AI turbofan digital twin application",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="main")
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=page_footer)])
    story = markdown_to_story(text, styles, families, doc.width)
    doc.build(story)
    return pdf_path


def main(argv: list[str] | None = None) -> int:
    argv = argv or sys.argv[1:]
    source = Path(argv[0]) if argv else PROJECT_ROOT / "docs" / "VALIDATION_REPORT.md"
    target = Path(argv[1]) if len(argv) > 1 else OUTPUT_DIR / "AERO-TWIN-AI_Validation_Report.pdf"
    path = render(source, target)
    print(f"PDF written: {path} ({path.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
