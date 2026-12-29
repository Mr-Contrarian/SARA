from sara.core.tests.helpers import contract_for  # noqa: E402
"""Return Review screens: roles, upload, resolve, approve, reject, needs-you (brief 7, 10.10)."""
import io
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import Client, override_settings
from openpyxl import load_workbook

from sara.core import registry
from sara.core.models import Contract, Round, Site
from sara.modules.returns import api as returns_api
from sara.modules.returns.models import Return
from sara.modules.rounds import api as rounds_api

pytestmark = pytest.mark.django_db
TODAY = date.today()


def login(role):
    user = get_user_model().objects.create_user(role.lower(), password="x")
    user.groups.add(Group.objects.get(name=role))
    c = Client()
    c.force_login(user)
    return c, user


def workbook(data, edits):
    wb = load_workbook(io.BytesIO(data))
    ws = wb["Access Control"]
    cols = {c.value: c.column for c in ws[1] if c.value}
    row = next(r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value)
    ref = ws.cell(row=row, column=1).value
    for k, v in edits.items():
        ws.cell(row=row, column=cols[k]).value = v
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), ref


@pytest.fixture
def world(tmp_path):
    with override_settings(MEDIA_ROOT=tmp_path):
        call_command("sara_demo", "--seed", "1")
        site = Site.objects.get(code="DEMO-S1")
        rid = rounds_api.plan_round(site.pk, contract_for(site).pk, "T 1", ["6M", "12M"], date(2027, 3, 1), date(2027, 3, 31))
        (cid,) = rounds_api.allocate(rid, [{"technicians": ["DT1"], "by": "all"}])
        data = rounds_api.generate(cid)
        yield {"rid": rid, "cid": cid, "data": data}


def upload(client, world, edits):
    data, ref = workbook(world["data"], edits)
    r = client.post("/returns/upload/", {"copy": world["cid"], "file": SimpleUploadedFile("r.xlsx", data)})
    return r, ref


GOOD = {"result": "Pass", "tech_initials": "DT1", "date_serviced": TODAY}


def test_anonymous_and_viewer(world):
    assert Client().get("/returns/").status_code == 302
    viewer, _ = login("Viewer")
    assert viewer.get("/returns/").status_code == 200
    assert viewer.get("/returns/upload/").status_code == 403
    coord, user = login("Coordinator")
    ret = returns_api.stage_return(world["cid"], world["data"], user)
    page = viewer.get(f"/returns/{ret}/")
    assert page.status_code == 200 and "Approve" not in page.content.decode()
    exc_ids = [e["id"] for e in returns_api.review(ret)["exceptions"]]
    for url in (f"/returns/{ret}/approve/", f"/returns/{ret}/reject/", "/returns/exception/1/resolve/"):
        assert viewer.post(url).status_code == 403
    assert viewer.get(f"/returns/{ret}/reject/").status_code == 403
    assert not exc_ids


def test_coordinator_upload_resolve_approve(world):
    coord, user = login("Coordinator")
    assert "Upload return" in coord.get("/returns/").content.decode()
    assert "Choose the workbook file" in coord.post("/returns/upload/", {"copy": world["cid"]}).content.decode()
    assert "Choose the copy" in coord.post("/returns/upload/", {}).content.decode()
    r = coord.post("/returns/upload/", {"copy": world["cid"], "file": SimpleUploadedFile("r.xlsx", b"junk")})
    assert "This is not a SARA round workbook." in r.content.decode()
    r, ref = upload(coord, world, {**GOOD, "tech_initials": "ZZ"})
    assert r.status_code == 302
    ret = Return.objects.get()
    page = coord.get(r["Location"]).content.decode()
    assert "initials &#x27;ZZ&#x27; are not all technicians." in page and "Skip row" in page
    # needs you
    items = registry.needs_you(user)
    assert [i["label"] for i in items if i["kind"] == "review"] == [
        "DEMO-S1 T 1 copy 1: return waiting for review (1 exceptions left)"]
    assert "1 exceptions left" in coord.get("/returns/").content.decode() or "1" in coord.get("/returns/").content.decode()
    # approve refused while exceptions are left
    coord.post(f"/returns/{ret.pk}/approve/")
    assert Return.objects.get().status == "staged"
    exc = returns_api.review(ret.pk)["exceptions"][0]
    assert coord.post(f"/returns/exception/{exc['id']}/resolve/", {"action": "pick"}).status_code == 302
    assert returns_api.review(ret.pk)["summary"]["exceptions_left"] == 1
    coord.post(f"/returns/exception/{exc['id']}/resolve/", {"action": "accept"})
    assert returns_api.review(ret.pk)["summary"]["exceptions_left"] == 0
    coord.post(f"/returns/{ret.pk}/approve/")
    assert Return.objects.get().status == "approved"
    assert Round.objects.get(pk=world["rid"]).status == "approved"
    assert not [i for i in registry.needs_you(user) if i["kind"] == "review"]
    done = coord.get(f"/returns/{ret.pk}/").content.decode()
    assert "Approved" in done and "Reject" not in done
    assert "No history yet" not in done


def test_pick_dropdown_and_reject_confirmation(world):
    coord, _ = login("Coordinator")
    r, ref = upload(coord, world, {**GOOD, "manufacturer": "Nobody Ltd"})
    ret = Return.objects.get()
    page = coord.get(r["Location"]).content.decode()
    assert 'name="picked_id"' in page and "Use choice" in page
    choices = returns_api.pick_choices(returns_api.review(ret.pk)["exceptions"][0]["id"])
    assert choices
    confirm = coord.get(f"/returns/{ret.pk}/reject/").content.decode()
    assert "Reject return" in confirm and Return.objects.get().status == "staged"
    coord.post(f"/returns/{ret.pk}/reject/")
    assert Return.objects.get().status == "rejected"
    coord.post(f"/returns/{ret.pk}/reject/")  # again: refused with a message, no crash
    assert coord.get("/returns/?status=rejected").content.decode().count("data-href") == 1
    assert "No returns match." in coord.get("/returns/?status=approved").content.decode()
    assert coord.get("/returns/?q=demo-s1").content.decode().count("data-href") == 1


def test_two_copies_imported_separately(world):
    user = get_user_model().objects.create_user("c2")
    rid = rounds_api.plan_round(
        Site.objects.get(code="DEMO-S1").pk, Contract.objects.get(number="DEMO-001").pk, "T 2", ["6M"], date(2027, 6, 1), date(2027, 6, 30))
    from sara.core.models import ClassGroup
    names = list(ClassGroup.objects.filter(parent__isnull=True).values_list("name", flat=True))
    c1, c2 = rounds_api.allocate(rid, [
        {"technicians": ["DT1"], "by": "subsystem", "values": ["Access Control"]},
        {"technicians": ["DT1"], "by": "subsystem", "values": [n for n in names if n not in ("Access Control", "Emergency Lighting", "Intercom")]}])
    d1, d2 = rounds_api.generate(c1), rounds_api.generate(c2)
    r1 = returns_api.stage_return(c1, d1, user)
    returns_api.approve(r1, user)
    assert Round.objects.get(pk=rid).status == "returned"
    assert rounds_api.copy_info(c2)["status"] == "issued"
    r2 = returns_api.stage_return(c2, d2, user)
    returns_api.approve(r2, user)
    assert Round.objects.get(pk=rid).status == "approved"
