"""Shared test setup: a generated demo copy that can be edited, returned and approved (as returns' tests do)."""
import io
from datetime import date

from django.contrib.auth import get_user_model
from openpyxl import load_workbook

from sara.core.models import Contract, Site
from sara.modules.returns import api as returns_api
from sara.modules.rounds import api as rounds_api

SHEET = "Access Control"
GOOD = {"result": "Pass", "tech_initials": "DT1", "date_serviced": date.today()}


class W:
    def __init__(self, frequencies=("6M", "12M")):
        self.site = Site.objects.get(code="DEMO-S1")
        self.round_id = rounds_api.plan_round(
            self.site.pk, Contract.objects.get(number="DEMO-001").pk, "B 1", list(frequencies), date(2027, 3, 1), date(2027, 3, 31))
        (self.copy_id,) = rounds_api.allocate(self.round_id, [{"technicians": ["DT1"], "by": "all"}])
        self.data = rounds_api.generate(self.copy_id)
        wb = load_workbook(io.BytesIO(self.data))
        ws = wb[SHEET]
        self.refs = [ws.cell(row=r, column=1).value for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value]
        self.user = get_user_model().objects.get_or_create(username="coord")[0]

    def edit(self, actions):
        wb = load_workbook(io.BytesIO(self.data))
        for ref, values in actions:
            ws = wb[SHEET]
            cols = {c.value: c.column for c in ws[1] if c.value}
            row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value == ref)
            for key, value in values.items():
                ws.cell(row=row, column=cols[key]).value = value
        out = io.BytesIO()
        wb.save(out)
        return out.getvalue()

    def stage(self, actions):
        self.ret = returns_api.stage_return(self.copy_id, self.edit(actions), self.user)
        return self.ret

    def exceptions(self):
        return returns_api.review(self.ret)["exceptions"]

    def resolve_all(self, action="accept"):
        for e in self.exceptions():
            if not e["resolution"]:
                returns_api.resolve(e["id"], action, self.user)
