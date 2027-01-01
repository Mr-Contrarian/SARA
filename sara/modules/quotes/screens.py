"""Quote Builder screens: the quotes list and the quote record (declared, stage 4c)."""
from sara.core import screens
from sara.core.screens import Column, ListScreen, Panel, RecordScreen

from . import builder

HELP = "quote-builder.the-quotes-list"

TONES = {"draft": "neutral", "issued": "info", "approved": "good", "rejected": "attention", "expired": "attention"}


def _ex_gst(q):
    subtotal = getattr(q, "subtotal", None) or 0
    return f"{builder.totals_for(subtotal, q.contract.gst_setting).ex_gst:,.2f}"


QUOTES = ListScreen(
    key="quotes.quotes", title="Quotes", help_key=HELP,
    columns=[Column("number", "Number"), Column("contract", "Contract"), Column("site", "Site"),
             Column("status", "Status"), Column("client_ref", "Client ref"),
             Column("total", "Total ex GST", numeric=True), Column("issued_on", "Issued on"),
             Column("valid_until", "Valid until")],
    default_columns=["number", "contract", "site", "status", "client_ref", "total", "issued_on", "valid_until"],
    model="quotes.Quote", page_size=100,
    display={"contract": lambda o: o.contract.number, "site": lambda o: o.site.code if o.site_id else "",
             "total": _ex_gst, "issued_on": lambda o: o.issued_on.isoformat() if o.issued_on else "",
             "valid_until": lambda o: o.valid_until.isoformat() if o.valid_until else ""},
    row_url=lambda o: f"/quotes/{o.pk}/",
)

QUOTE_RECORD = RecordScreen(key="quotes.quote_record", panels=[
    Panel("header", "Header", "quotes/panels/header.html", required=True, help_key="quote-builder.the-quote-record"),
    Panel("defects", "Defects", "quotes/panels/defects.html", help_key="quote-builder.defects-on-a-quote"),
    Panel("lines", "Lines", "quotes/panels/lines.html", help_key="quote-builder.quote-lines"),
    Panel("totals", "Totals", "quotes/panels/totals.html", help_key="quote-builder.totals-and-gst"),
])


def register_all():
    for screen in (QUOTES, QUOTE_RECORD):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
