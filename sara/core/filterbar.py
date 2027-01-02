"""A GET filter bar for list screens: selects and a text box, drawn as one form above the list.

    bar = filterbar.Bar(request, [filterbar.Select("client", "Client", [(1, "ACME")])], text=True)
    qs = qs.filter(client_id=bar["client"]) if bar["client"] else qs
    lists.serve(..., filters_html=bar.html())

Values come from request.GET; `bar["name"]` is the chosen value ("" when none), `bar.text` the search text.
A filter that is not set never narrows the list. `bar.int("client")` is the value as an int or None.
"""
from dataclasses import dataclass

from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe


@dataclass
class Select:
    name: str
    label: str
    options: list  # [(value, label)]
    any_label: str = "Any"


@dataclass
class Date:
    name: str
    label: str


class Bar:
    def __init__(self, request, selects=(), text=True, text_label="Search", dates=()):
        self.selects, self.dates = list(selects), list(dates)
        self.has_text, self.text_label = text, text_label
        self.values = {s.name: request.GET.get(s.name, "").strip() for s in self.selects}
        self.values.update({d.name: request.GET.get(d.name, "").strip() for d in self.dates})
        self.text = request.GET.get("q", "").strip() if text else ""

    def __getitem__(self, name):
        return self.values.get(name, "")

    def int(self, name):
        value = self[name]
        return int(value) if value.isdigit() else None

    def active(self):
        return bool(self.text or any(self.values.values()))

    def html(self):
        parts = []
        for s in self.selects:
            chosen = self[s.name]
            options = [("", s.any_label)] + [(str(v), label) for v, label in s.options]
            opts = format_html_join(
                "", '<option value="{}"{}>{}</option>',
                ((v, " selected" if v == chosen else "", label) for v, label in options))
            parts.append(format_html('<label>{} <select name="{}">{}</select></label> ', s.label, s.name, opts))
        for d in self.dates:
            parts.append(format_html('<label>{} <input type="date" name="{}" value="{}"></label> ',
                                     d.label, d.name, self[d.name]))
        if self.has_text:
            parts.append(format_html('<label>{} <input type="search" name="q" value="{}"></label> ',
                                     self.text_label, self.text))
        parts.append(mark_safe('<button type="submit" class="btn btn-small">Filter</button>'))
        return format_html('<form method="get" class="filter-bar">{}</form>', format_html_join("", "{}", ((p,) for p in parts)))
