"""Customer outputs of a quote (stage 4c, spec 8c.5 and section 10): a PDF (reportlab) and an Excel sheet.

Only what the customer may see: company, client, site, number, dates, client ref, lines grouped by defect
(asset ref, location, defect description), totals and validity. Never the technician's estimates, notes, cost,
markup, rate rule or any internal field."""
from __future__ import annotations

import io
from collections import OrderedDict

from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from sara.core.models import CompanyDetails

from . import builder


def groups(quote):
    """[(heading, [line, ...])] : one group per defect in the quote's order, then the general lines."""
    lines = list(quote.lines.select_related("defect__asset", "defect__location"))
    out = OrderedDict()
    for qd in quote.quote_defects.select_related("defect__asset", "defect__location"):
        out[qd.defect_id] = (defect_heading(qd.defect), [])
    general = []
    for ln in lines:
        (out[ln.defect_id][1] if ln.defect_id in out else general).append(ln)
    result = [v for v in out.values() if v[1]]
    if general:
        result.append(("General", general))
    return result


def defect_heading(defect) -> str:
    asset = defect.asset.asset_ref if defect.asset_id else ""
    loc = defect.asset.location if defect.asset_id else defect.location
    where = " / ".join(loc.path()) if loc else ""
    ids = []  # the client asset ID, the site asset ref and the barcode, where set (stage 4c-2 brief 1.6)
    if defect.asset_id:
        for label, role in (("Client ID", "client_asset_id"), ("Site ref", "site_ref"), ("Barcode", "barcode")):
            value = str(defect.asset.value(role)).strip()
            if value:
                ids.append(f"{label} {value}")
    return " - ".join(p for p in (asset, *ids, where, defect.description.strip()) if p)


def line_text(ln) -> str:
    if ln.kind == "labour":
        return f"{ln.description} ({ln.billed_hours} h at {ln.unit_price})"
    return ln.description


def _qty(ln):
    return "" if ln.kind == "labour" else f"{ln.qty.normalize():f}"


def _header_facts(quote):
    return [("Quote", quote.number), ("Client", quote.contract.client.name),
            ("Site", f"{quote.site.name} ({quote.site.code})" if quote.site_id else ""),
            ("Contract", f"{quote.contract.number} {quote.contract.name}"),
            ("Issued", quote.issued_on.isoformat() if quote.issued_on else "Draft"),
            ("Valid until", quote.valid_until.isoformat() if quote.valid_until else ""),
            ("Client reference", quote.client_ref)]


def pdf(quote) -> bytes:
    company, totals = CompanyDetails.load(), builder.quote_totals(quote)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, pageCompression=0, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm,
                            bottomMargin=15 * mm, title=f"Quote {quote.number}", author=company.name or "SARA")
    styles = getSampleStyleSheet()
    small, body = styles["BodyText"], styles["BodyText"]
    story = []
    if company.logo:
        try:
            with company.logo.open("rb") as fh:
                image = Image(io.BytesIO(fh.read()))
            ratio = min(60 * mm / image.imageWidth, 25 * mm / image.imageHeight, 1)
            image.drawWidth, image.drawHeight = image.imageWidth * ratio, image.imageHeight * ratio
            image.hAlign = "LEFT"
            story += [image, Spacer(1, 3 * mm)]
        except Exception:  # an unreadable logo never stops a quote
            pass
    block = [company.name, f"ABN {company.abn}" if company.abn else "", company.address, company.phone, company.email]
    story.append(Paragraph("<br/>".join(escape(x) for x in block if x).replace("\n", "<br/>"), body))
    story += [Spacer(1, 6 * mm), Paragraph(f"Quote {escape(quote.number)}", styles["Title"])]
    facts = Table([[Paragraph(f"<b>{k}</b>", body), Paragraph(escape(v), body)] for k, v in _header_facts(quote) if v],
                  colWidths=[35 * mm, 145 * mm])
    facts.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [facts, Spacer(1, 6 * mm)]
    for heading, lines in groups(quote):
        rows = [["Description", "Qty", "Unit price", "Total"]]
        rows += [[Paragraph(escape(line_text(ln)), small), _qty(ln), f"{ln.unit_price:,.2f}", f"{ln.line_total:,.2f}"]
                 for ln in lines]
        table = Table(rows, colWidths=[100 * mm, 20 * mm, 30 * mm, 30 * mm], repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story += [Paragraph(f"<b>{escape(heading)}</b>", body), Spacer(1, 1 * mm), table, Spacer(1, 4 * mm)]
    sums = Table([["Subtotal" if totals.setting != "inclusive" else "Total before GST", f"{totals.ex_gst:,.2f}"],
                  [totals.gst_label, f"{totals.gst:,.2f}"], ["Total", f"{totals.total:,.2f}"]],
                 colWidths=[150 * mm, 30 * mm], hAlign="RIGHT")
    sums.setStyle(TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"),
                              ("LINEABOVE", (0, 2), (-1, 2), 0.5, colors.black)]))
    story += [sums, Spacer(1, 6 * mm)]
    if quote.valid_until:
        story.append(Paragraph(f"This quote is valid until {quote.valid_until.isoformat()}.", body))
    doc.build(story)
    return buf.getvalue()


def xlsx(quote) -> bytes:
    company, totals = CompanyDetails.load(), builder.quote_totals(quote)
    wb = Workbook()
    ws = wb.active
    ws.title = "Quote"
    ws.append([company.name])
    for line in (f"ABN {company.abn}" if company.abn else "", company.address, company.phone, company.email):
        if line:
            ws.append([line])
    ws.append([])
    for k, v in _header_facts(quote):
        ws.append([k, v])
    ws.append([])
    head = ["Asset ref", "Location", "Defect", "Description", "Qty", "Unit price", "Total"]
    ws.append(head)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for heading, lines in groups(quote):
        first = lines[0].defect
        asset = first.asset.asset_ref if first and first.asset_id else ""
        loc = (first.asset.location if first.asset_id else first.location) if first else None
        for ln in lines:
            ws.append([asset, " / ".join(loc.path()) if loc else "", first.description.strip() if first else "General",
                       line_text(ln), float(ln.qty) if ln.kind != "labour" else None, float(ln.unit_price),
                       float(ln.line_total)])
    ws.append([])
    for label, value in (("Subtotal" if totals.setting != "inclusive" else "Total before GST", totals.ex_gst),
                         (totals.gst_label, totals.gst), ("Total", totals.total)):
        ws.append(["", "", "", "", "", label, float(value)])
    if quote.valid_until:
        ws.append([f"Valid until {quote.valid_until.isoformat()}"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
