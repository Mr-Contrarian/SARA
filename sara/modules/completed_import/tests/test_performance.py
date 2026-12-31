"""Stage 4a5-1 brief section 6 performance: a completed workbook of 1500 rows previews and stages in under 20 s."""
import io
import time
from datetime import date

import pytest
from openpyxl import Workbook
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext

from sara.core.assets import create_assets
from sara.core.models import Asset, Field, Frequency, Site
from sara.modules.completed_import import importer
from sara.modules.register_import import api as register_api
from sara.modules.rounds import api as rounds_api
from sara.modules.returns import api as returns_api
from sara.core.tests.helpers import contract_for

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

    assert len(returns_api.review(return_id)["results"]) == ROWS
    assert previewed + staged < LIMIT


# ---- through the screens (fix round 2): upload, map, Preview and Stage on the import screen ----------

def _role_field(role, key, label):
    found = Field.objects.filter(role=role).first()
    return found or Field.objects.create(key=key, label=label, type="text", role=role, audience="customer")


@pytest.fixture
def screen_world(tmp_path):
    from sara.core.models import AssetClass, ClassGroup, Location, Technician
    from sara.core.tests.helpers import make_contract, make_site
    from sara.modules.work_order_rules.api import upsert_rule

    with override_settings(MEDIA_ROOT=tmp_path):
        contract = make_contract()
        site = make_site(contract, code="PERF1")
        ref = _role_field("site_ref", "site_ref", "Site asset ref")
        desc = _role_field("description", "description", "Description")
        model = _role_field("model", "model", "Model")
        group = ClassGroup.objects.get(name="CCTV")
        cls = AssetClass.objects.get_or_create(group=group, name="Perf camera")[0]
        loc = Location.objects.create(site=site, level1="Block A", level2="Ground", level3="Main")
        create_assets([(site.pk, loc.pk, cls.pk, {ref.key: f"T{n}", desc.key: f"Camera {n}", model.key: "Cam-9"}, "")
                       for n in range(1, ROWS + 1)])
        upsert_rule(contract_id=contract.pk, site_id=site.pk, class_group_id=group.pk,
                    frequency_id=Frequency.objects.get(code="6M").pk, valid_from=date(2027, 1, 1))
        Technician.objects.get_or_create(initials="DT1", defaults={"name": "Perf tech"})
        rid = rounds_api.plan_round(site.pk, contract.pk, "Perf screen", ["6M"], date(2027, 3, 1), date(2027, 3, 31))
        (copy_id,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
        yield {"site": site, "rid": rid, "copy_id": copy_id, "keys": (ref.key, desc.key, model.key)}


def _completed_workbook():
    wb = Workbook()
    ws = wb.active
    ws.title = "Done"
    ws.append(["Site ref", "Description", "Model", "Result", "Initials", "Level 1"])
    for n in range(1, ROWS + 1):
        ws.append([f"T{n}", f"Camera {n}", "Cam-9", "Y", "AB", "Block A"])
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def test_1500_rows_preview_and_stage_through_the_screen_under_20_seconds(screen_world):
    from django.contrib.auth.models import Group
    from django.core.files.uploadedfile import SimpleUploadedFile
    from django.test import Client

    user = get_user_model().objects.create_user("perf_screen")
    user.groups.add(Group.objects.get(name="Coordinator"))
    client = Client()
    client.force_login(user)
    url = f"/completed-import/round/{screen_world['rid']}/completed/"
    resp = client.post(url, {"action": "upload", "file": SimpleUploadedFile("done.xlsx", _completed_workbook())})
    assert resp.status_code == 302
    page = resp["Location"]
    ref_key, desc_key, model_key = screen_world["keys"]
    form = {"form": "map", "sheet": "Done", "heading_row": "1", "site_ref_heading": "Site ref",
            "service_date": "2027-03-10", "default_initials": "",
            "target-0": ref_key, "target-1": desc_key, "target-2": model_key, "target-3": "result",
            "target-4": "tech_initials", "target-5": "level1", "vsrc-0": "Y", "vtarget-0": "Pass"}

    started = time.perf_counter()
    resp = client.post(page, {**form, "action": "preview"})
    previewed = time.perf_counter() - started
    assert resp.status_code == 200 and not resp.context["errors"]
    assert resp.context["summary"]["matched"] == ROWS and resp.context["summary"]["new"] == 0

    started = time.perf_counter()
    with CaptureQueriesContext(connection) as queries:
        resp = client.post(page, {**form, "action": "stage"})
    staged = time.perf_counter() - started
    print(f"screen preview {previewed:.2f}s stage {staged:.2f}s queries {len(queries)}")
    assert len(queries) < ROWS // 5, "the stage path must not query once per row"
    assert resp.status_code == 302, resp.context and resp.context.get("errors")
    return_id = int(resp["Location"].strip("/").split("/")[-1])
    assert len(returns_api.review(return_id)["results"]) == ROWS
    assert previewed + staged < LIMIT
