"""Stage 4a5-1 brief section 6 performance: a completed workbook of 1500 rows previews and stages in under 20 s."""
import io
import time
from datetime import date

import pytest
from openpyxl import Workbook
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import override_settings

from sara.core.assets import create_assets
from sara.core.models import Asset, Field, Site
from sara.modules.completed_import import importer
from sara.modules.register_import import api as register_api
from sara.modules.rounds import api as rounds_api
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import ReturnRow
from sara.modules.returns.tests.test_api import contract_for

pytestmark = pytest.mark.django_db
ROWS = 1500
LIMIT = 20.0


@pytest.fixture
def world(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        yield


def test_1500_rows_preview_and_stage_under_20_seconds(world):
    field, _ = Field.objects.get_or_create(
        key="site_ref", defaults={"label": "Site asset ref", "type": "text", "role": "site_ref", "audience": "customer"})
    site = Site.objects.get(code="DEMO-S1")
    template = list(Asset.objects.filter(site=site, status=Asset.Status.ACTIVE)[:20])
    rows = []
    for n in range(ROWS):
        t = template[n % len(template)]
        rows.append((site.pk, t.location_id, t.asset_class_id, {**(t.values or {}), field.key: f"PF{n + 1}"},
                     t.rate_variant))
    create_assets(rows)
    round_id = rounds_api.plan_round(site.pk, contract_for(site).pk, "Perf 1", ["6M", "12M"], date(2027, 3, 1),
                                     date(2027, 3, 31))
    (copy_id,) = rounds_api.allocate(round_id, [{"technicians": ["DT1"], "by": "all"}])
    copy_ids = set(rounds_api.copy_asset_ids(copy_id))
    assert len(copy_ids) >= ROWS
    user = get_user_model().objects.create_user("perf_coord")

    wb = Workbook()
    ws = wb.active
    ws.title = "Done"
    ws.append(["Ref", "Outcome", "By"])
    for i in range(ROWS):
        ws.append([f"PF{i + 1}", "Y" if i % 7 else "N", "AB"])
    buffer = io.BytesIO()
    wb.save(buffer)

    started = time.perf_counter()
    sheet = register_api.read(buffer.getvalue(), "Done", 1)
    assert len(sheet.rows) == ROWS
    built, summary = importer.build_rows(
        sheet, column_keys={"Outcome": "result", "By": "tech_initials"}, site_ref_heading="Ref",
        value_map={"y": "Pass", "n": "Fail - defect raised"}, service_date="2027-03-10", default_initials="",
        site_id=site.pk, copy_asset_ids=copy_ids)
    previewed = time.perf_counter() - started
    assert summary["read"] == ROWS and summary["matched"] == ROWS and summary["new"] == 0

    started = time.perf_counter()
    return_id = returns_api.stage_rows(copy_id, built, b"xlsx", user, "perf.xlsx")
    staged = time.perf_counter() - started
    print(f"read+preview {previewed:.2f}s stage {staged:.2f}s")

    assert ReturnRow.objects.filter(return_ref_id=return_id).count() == ROWS
    assert previewed + staged < LIMIT
