"""Stage 4b-1 section 1: managed list components (add row, edit in place, reorder, delete), no code of their own."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import override_settings

from sara.core import screens
from sara.core.models import AuditEntry, ValueListGroup

from .urls_lists import GROUPS, PANEL

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("reg")]
URL = "/t/groups/"
AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


@pytest.fixture(autouse=True)
def _urls():
    with override_settings(ROOT_URLCONF="sara.core.tests.urls_lists"):
        yield


@pytest.fixture
def reg():
    screens.register(GROUPS)
    screens.register(PANEL)
    yield
    screens.unregister("t.groups")
    screens.unregister("t.panel")


def login(client, role, name=None):
    user = get_user_model().objects.create_user(name or role.lower(), password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def make(*names):
    return [ValueListGroup.objects.create(name=n, order=i) for i, n in enumerate(names, start=1)]


def test_page_draws_add_row_and_handles(client):
    login(client, "Admin")
    make("A", "B")
    html = client.get(URL).content.decode()
    assert 'id="add-form"' in html and "drag-handle" in html and 'value="move"' in html


def test_add_row_valid_appends_in_order(client):
    login(client, "Admin")
    make("A", "B")
    r = client.post(URL, {"_action": "add", "name": "C"})
    assert r.status_code == 302
    assert list(ValueListGroup.objects.exclude(name="General").order_by("order").values_list("name", flat=True)) == ["A", "B", "C"]


def test_add_row_invalid_shows_message_on_the_cell_and_keeps_the_value(client):
    login(client, "Admin")
    make("A")
    r = client.post(URL, {"_action": "add", "name": "A"})
    assert r.status_code == 200
    html = r.content.decode()
    assert "already exists" in html and 'value="A"' in html
    assert ValueListGroup.objects.filter(name="A").count() == 1


def test_add_json_errors(client):
    login(client, "Admin")
    r = client.post(URL, {"_action": "add", "name": ""}, **AJAX)
    assert r.status_code == 422 and "name" in r.json()["errors"]


def test_edit_in_place_saves_and_audits(client):
    login(client, "Admin")
    (a,) = make("A")
    r = client.post(URL, {"_action": "cell", "pk": a.pk, "field": "name", "name": "Z"}, **AJAX)
    assert r.status_code == 200 and r.json()["ok"]
    a.refresh_from_db()
    assert a.name == "Z"
    assert AuditEntry.objects.filter(model="core.ValueListGroup", object_id=str(a.pk)).exists()


def test_edit_in_place_refused_keeps_old_value(client):
    login(client, "Admin")
    a, _b = make("A", "B")
    r = client.post(URL, {"_action": "cell", "pk": a.pk, "field": "name", "name": "B"}, **AJAX)
    assert r.status_code == 422 and r.json()["errors"]["name"]
    a.refresh_from_db()
    assert a.name == "A"


def test_edit_plain_post_redisplays_the_error(client):
    login(client, "Admin")
    a, _b = make("A", "B")
    r = client.post(URL, {"_action": "cell", "pk": a.pk, "field": "name", "name": "B"})
    assert r.status_code == 200 and "already exists" in r.content.decode()


def test_column_not_editable_is_refused(client):
    login(client, "Admin")
    (a,) = make("A")
    assert client.post(URL, {"_action": "cell", "pk": a.pk, "field": "order", "order": "9"}).status_code == 400


def test_viewer_cannot_change_and_sees_read_only_cells(client):
    login(client, "Viewer")
    (a,) = make("A")
    html = client.get(URL).content.decode()
    assert 'id="add-form"' not in html and "drag-handle" not in html and 'name="name"' not in html
    assert client.post(URL, {"_action": "cell", "pk": a.pk, "field": "name", "name": "Z"}).status_code == 403
    assert client.post(URL, {"_action": "add", "name": "Q"}).status_code == 403
    assert client.post(URL, {"_action": "reorder", "ids": str(a.pk)}).status_code == 403
    assert client.post(URL, {"_action": "delete", "pk": a.pk}).status_code == 403


def test_reorder_saves_sequence_with_one_audit_entry(client):
    login(client, "Admin")
    a, b, c = make("A", "B", "C")
    before = AuditEntry.objects.count()
    r = client.post(URL, {"_action": "reorder", "ids": f"{c.pk},{a.pk},{b.pk}"}, **AJAX)
    assert r.status_code == 200
    assert [g.name for g in ValueListGroup.objects.exclude(name="General").order_by("order")] == ["C", "A", "B"]
    new = AuditEntry.objects.filter(object_id="order", model="core.ValueListGroup")
    assert new.count() == 1 and AuditEntry.objects.count() - before >= 1


def test_reorder_of_a_partial_or_stale_list_is_refused(client):
    login(client, "Admin")
    a, b, c = make("A", "B", "C")
    r = client.post(URL, {"_action": "reorder", "ids": f"{b.pk},{a.pk}"}, **AJAX)
    assert r.status_code == 422
    assert [g.name for g in ValueListGroup.objects.exclude(name="General").order_by("order")] == ["A", "B", "C"]
    assert client.post(URL, {"_action": "reorder", "ids": "x,y"}).status_code == 400


def test_move_up_and_down_work_as_plain_posts(client):
    login(client, "Admin")
    a, b, c = make("A", "B", "C")
    client.post(URL, {"_action": "move", "pk": c.pk, "dir": "up"})
    assert [g.name for g in ValueListGroup.objects.exclude(name="General").order_by("order")] == ["A", "C", "B"]
    client.post(URL, {"_action": "move", "pk": a.pk, "dir": "down"})
    assert [g.name for g in ValueListGroup.objects.exclude(name="General").order_by("order")] == ["C", "A", "B"]
    client.post(URL, {"_action": "move", "pk": c.pk, "dir": "up"})  # already first: no change
    assert [g.name for g in ValueListGroup.objects.exclude(name="General").order_by("order")] == ["C", "A", "B"]


def test_delete_and_refused_delete_shows_why(client):
    from sara.core.models import ValueList

    login(client, "Admin")
    a, b = make("A", "B")
    ValueList.objects.create(group=b, key="k", name="K")
    client.post(URL, {"_action": "delete", "pk": a.pk})
    assert not ValueListGroup.objects.filter(pk=a.pk).exists()
    assert "Delete" not in client.get(URL).content.decode().split("<tbody>")[1].split("</tbody>")[0]
    r = client.post(URL, {"_action": "delete", "pk": b.pk}, **AJAX)
    assert r.status_code == 422 and "value lists" in r.json()["message"]
    assert ValueListGroup.objects.filter(pk=b.pk).exists()


def test_unknown_action_and_row_are_refused(client):
    login(client, "Admin")
    assert client.post(URL, {"_action": "nope"}).status_code == 400
    assert client.post(URL, {"_action": "cell", "pk": 999999, "field": "name", "name": "x"}).status_code == 404


# ---- side panel ----

PANEL_URL = "/t/panel/"


def test_panel_opens_over_the_list_and_saves_with_a_plain_post(client):
    login(client, "Admin")
    (a,) = make("A")
    html = client.get(f"{PANEL_URL}?panel={a.pk}").content.decode()
    assert 'id="side-panel"' in html and "<table" in html  # the list stays under the panel
    r = client.post(PANEL_URL, {"_action": "panel", "pk": a.pk, "name": "Z", "order": 5})
    assert r.status_code == 302
    a.refresh_from_db()
    assert (a.name, a.order) == ("Z", 5)


def test_panel_add_new_and_invalid_keeps_the_panel_open(client):
    login(client, "Admin")
    make("A")
    assert 'id="side-panel"' in client.get(f"{PANEL_URL}?panel=new").content.decode()
    r = client.post(PANEL_URL, {"_action": "panel", "pk": "new", "name": "A", "order": 1})
    assert r.status_code == 200 and 'id="side-panel"' in r.content.decode() and "already exists" in r.content.decode()
    r = client.post(PANEL_URL, {"_action": "panel", "pk": "new", "name": "N", "order": 9})
    assert r.status_code == 302 and ValueListGroup.objects.filter(name="N").exists()


def test_panel_needs_change_permission(client):
    login(client, "Viewer")
    (a,) = make("A")
    assert client.get(f"{PANEL_URL}?panel={a.pk}").status_code == 403
    assert client.post(PANEL_URL, {"_action": "panel", "pk": a.pk, "name": "Z", "order": 1}).status_code == 403
