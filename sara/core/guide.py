"""The user guide: Markdown pages in docs/guide, one per feature of spec section 3."""
import html
import re
from pathlib import Path

import markdown
from django.conf import settings
from django.utils.text import slugify

GUIDE_PAGES = [
    "contract-builder", "class-library", "work-order-rules", "sheet-designer", "round-generator",
    "return-review", "asset-register", "rate-card", "labour-card", "severity-scales",
    "quote-builder", "billing", "reports", "customer-templates", "help-mode", "user-accounts",
    "class-tree", "fields-and-value-lists", "containers", "getting-around", "import-register", "completed-import",
    "reference-import", "technicians", "company-details",
    "contracts-screens", "locations-and-assets", "manufacturers", "packages",
    "backups", "install-windows", "capture-next-visit", "defect-lifecycle",
]
H2 = re.compile(r"^##\s+(.+?)\s*$")


def page_path(page):
    return Path(settings.GUIDE_DIR) / f"{page}.md"


def read_page(page):
    if page not in GUIDE_PAGES or not page_path(page).exists():
        return None
    return page_path(page).read_text(encoding="utf-8")


def page_title(text):
    first = text.splitlines()[0] if text else ""
    return first[2:].strip() if first.startswith("# ") else ""


def headings(text):
    """(title, anchor) for each `## ` heading, skipping fenced code."""
    out, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        m = None if fenced else H2.match(line)
        if m:
            out.append((m.group(1), slugify(m.group(1))))
    return out


def render(text):
    """Markdown to HTML with id=<anchor> on each h2."""
    lines, fenced = [], False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        m = None if fenced else H2.match(line)
        if m:
            lines.append(f'\n<h2 id="{slugify(m.group(1))}">{html.escape(m.group(1))}</h2>\n')
        else:
            lines.append(line)
    return markdown.markdown("\n".join(lines), extensions=["fenced_code", "tables"])


def all_keys():
    """Every valid help key -> (page, anchor, title), read from the guide files."""
    keys = {}
    for page in GUIDE_PAGES:
        text = read_page(page)
        if text is None:
            continue
        for title, anchor in headings(text):
            keys[f"{page}.{anchor}"] = (page, anchor, title)
    return keys


def split_key(key):
    page, _, anchor = key.partition(".")
    return page, anchor
