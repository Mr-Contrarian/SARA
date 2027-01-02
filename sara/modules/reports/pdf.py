"""PDF output of a report dict (4a8 A5): the same columns and rows as the page and the Excel export, landscape A4."""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .excel import cell_text


def report_pdf(report: dict) -> bytes:
    styles = getSampleStyleSheet()
    small = styles["BodyText"].clone("cell", fontSize=7, leading=8.5)
    bold = styles["BodyText"].clone("boldcell", fontSize=7, leading=8.5, fontName="Helvetica-Bold")
    out = io.BytesIO()
    doc = SimpleDocTemplate(out, pagesize=landscape(A4), leftMargin=10 * mm, rightMargin=10 * mm, topMargin=10 * mm,
                            bottomMargin=10 * mm, title=report["title"])
    story = [Paragraph(escape(report["title"]), styles["Title"])]
    for line in (report["subtitle"], report["banner"]):
        if line:
            story.append(Paragraph(escape(line), styles["BodyText"]))
    for section in report["sections"]:
        story.append(Spacer(1, 4 * mm))
        if section["heading"]:
            story.append(Paragraph(escape(section["heading"]), styles["Heading3"]))
        columns = section["columns"]
        if not columns:
            continue
        table = [[Paragraph(escape(str(c)), bold) for c in columns]]
        for i, row in enumerate(section["rows"]):
            table.append([Paragraph(escape(cell_text(v)), bold if i in section["bold"] else small) for v in row])
        width = (landscape(A4)[0] - 20 * mm) / len(columns)
        t = Table(table, colWidths=[width] * len(columns), repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
        story.append(t)
    doc.build(story)
    return out.getvalue()
