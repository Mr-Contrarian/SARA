"""Stage 3a: round list and round page in the shell, rounds needs-you providers, role access."""
from datetime import date

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import Client

from sara.core import registry
from sara.core.models import AuditEntry, Round
from sara.modules.rounds import api
from sara.modules.rounds.models import WorkbookCopy
from sara.modules.rounds.tests.test_rounds import _media, two_copies, world  # noqa: F401  (fixtures)

pytestmark = pytest.mark.django_db


def login(role, name=None):
    user = get_user_model().objects.create_user(name or role.lower(), password="pw-for-tests-1")
    user.groups.add(Group.objects.get(name=role))
    c = Client()
    c.force_login(user)
    return c, user


@pytest.fixture
def coord():
    return login("Coordinator")[0]


@pytest.fixture
def viewer():
    return login("Viewer")[0]


def test_anonymous_sent_to_login(world):
    for url in ("/rounds/", f"/rounds/{world['rid']}/"):
        r = Client().get(url)
        assert r.status_code == 302 and "/accounts/login/" in r["Location"]


def test_list_default_columns_filters_and_row_link(coord, world):
    two_copies(world["rid"])
    body = coord.get("/rounds/").content.decode()
    assert "SX1" in body and "2027 H1/x" in body and "6M, 12M" in body and "2027-03-31" in body
    assert f'data-href="/rounds/{world["rid"]}/"' in body
    head = body.split("<thead>")[1].split("</thead>")[0]
    assert "Client" in head and "Contract" in head  # 4a2 brief 6
    assert "No rounds match." in coord.get("/rounds/?q=zzz").content.decode()
    assert "SX1" in coord.get("/rounds/?q=sx1").content.decode()
    assert "No rounds match." in coord.get("/rounds/?status=closed").content.decode()
    assert "SX1" in coord.get("/rounds/?status=all").content.decode()


def test_list_column_preference_adds_client_and_assets(coord, world):
    coord.post("/prefs/columns/rounds.rounds/", {"columns": "round,client,assets"})
    two_copies(world["rid"])
    body = coord.get("/rounds/").content.decode()
    head = body.split("<thead>")[1].split("</thead>")[0]
    assert "Client" in head and "Assets" in head and "Frequencies" not in head
    assert ">4<" in body  # four assets in the live copies


def test_round_page_panels_lifecycle_covers_and_split(coord, world):
    rid = world["rid"]
    body = coord.get(f"/rounds/{rid}/").content.decode()
    for key in ("summary", "copies", "allocation", "history"):
        assert f'data-panel="{key}"' in body
    assert 'data-panel="summary" data-required' in body
    assert "Unallocated: 4 asset(s)" in body and "Split by" not in body
    two_copies(rid)
    body = coord.get(f"/rounds/{rid}/").content.decode()
    assert "Block A" in body and "Block B" in body
    assert "Split by Block" not in body and "Unallocated: 0 asset(s)" in body
    assert '<li class="now">Planned</li>' in body and '<li class="">Issued</li>' in body
    api.generate(WorkbookCopy.objects.filter(round_id=rid).first().pk)
    body = coord.get(f"/rounds/{rid}/").content.decode()
    assert '<li class="done">Planned</li>' in body and '<li class="now">Issued</li>' in body
    assert "Download" in body


def test_round_page_history_lists_round_events(coord, world):
    two_copies(world["rid"])
    body = coord.get(f"/rounds/{world['rid']}/").content.decode()
    assert AuditEntry.objects.filter(model="rounds.WorkbookCopy").exists()
    assert "No history yet." not in body


def test_viewer_has_no_actions_and_gets_403_on_changes(viewer, world):
    rid = world["rid"]
    two_copies(rid)
    body = viewer.get(f"/rounds/{rid}/").content.decode()
    assert "Generate workbooks" not in body and "Allocate</a>" not in body
    assert viewer.get(f"/rounds/{rid}/allocate/").status_code == 403
    assert viewer.post(f"/rounds/{rid}/generate/").status_code == 403
    assert viewer.get("/rounds/").status_code == 200


def test_coordinator_can_allocate_and_generate(coord, world):
    rid = world["rid"]
    body = coord.get(f"/rounds/{rid}/").content.decode()
    assert "Generate workbooks" in body and f"/rounds/{rid}/allocate/" in body
    r = coord.post(f"/rounds/{rid}/allocate/", {
        "copies": "1", "copy-1-technicians": "AA", "copy-1-by": "all", "copy-1-values": "",
    })
    assert r.status_code == 302
    assert "Generated 1 workbook" in coord.post(f"/rounds/{rid}/generate/", follow=True).content.decode()
    assert Round.objects.get(pk=rid).status == Round.Status.ISSUED


def test_needs_you_not_allocated_then_copies_out(coord, world):
    _, user = login("Coordinator", "second")
    rid = world["rid"]
    items = registry.needs_you(user)
    assert [i["kind"] for i in items if "SX1" in i["label"]] == ["draft"]
    assert items[-1]["label"] == "SX1 2027 H1/x is not allocated yet"
    two_copies(rid)
    for cid in WorkbookCopy.objects.filter(round_id=rid).values_list("pk", flat=True):
        api.generate(cid)
    items = [i for i in registry.needs_you(user) if "SX1" in i["label"]]
    assert items == [{
        "kind": "due",
        "label": "SX1 2027 H1/x: 2 of 2 copies not returned (due 2027-03-31)",
        "url": f"/rounds/{rid}/",
    }]


def test_needs_you_hidden_without_view_permission(world):
    user = get_user_model().objects.create_user("nobody", password="pw-for-tests-1")
    assert not [i for i in registry.needs_you(user) if "SX1" in i["label"]]


def test_needs_you_due_label_without_end_date(coord, world):
    Round.objects.filter(pk=world["rid"]).update(planned_end=None)
    two_copies(world["rid"])
    for cid in WorkbookCopy.objects.filter(round_id=world["rid"]).values_list("pk", flat=True):
        api.generate(cid)
    _, user = login("Viewer", "v2")
    (item,) = [i for i in registry.needs_you(user) if "SX1" in i["label"]]
    assert item["label"] == "SX1 2027 H1/x: 2 of 2 copies not returned"
