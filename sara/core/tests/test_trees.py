"""Stage 4b-1 section 1.5: tree list component (add child, edit, sibling-only order, Move to... with impact)."""
import re

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import override_settings

from sara.core import screens
from sara.core.models import AssetClass, AuditEntry, ClassGroup

from .urls_lists import TREE

pytestmark = pytest.mark.django_db
URL = "/t/tree/"
AJAX = {"HTTP_X_REQUESTED_WITH": "fetch"}


@pytest.fixture(autouse=True)
def _setup():
    screens.register(TREE)
    with override_settings(ROOT_URLCONF="sara.core.tests.urls_lists"):
        yield
    screens.unregister("t.tree")


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(role.lower(), password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


@pytest.fixture
def world():
    top = ClassGroup.objects.create(name="TT Top", order=900)
    a = ClassGroup.objects.create(name="TT A", parent=top, order=1)
    b = ClassGroup.objects.create(name="TT B", parent=top, order=2)
    c = ClassGroup.objects.create(name="TT C", parent=b, order=1)
    k = AssetClass.objects.create(group=a, name="TT Cam")
    other = ClassGroup.objects.create(name="TT Other", order=901)
    return {"top": top, "a": a, "b": b, "c": c, "k": k, "other": other}


def kids(parent):
    return [g.name for g in ClassGroup.objects.filter(parent=parent).order_by("order", "name")]


def test_page_shows_nested_rows_with_controls(client, world):
    login(client)
    html = client.get(URL).content.decode()
    assert "TT Cam" in html and "Add child" in html and "Move to..." in html and "tree-toggle" in html


def test_add_child_group_and_class_stay_open(client, world):
    login(client)
    r = client.post(URL, {"_action": "add_child", "kind": "group", "parent": world["a"].pk, "name": "TT New"})
    assert r.status_code == 302 and f"add={world['a'].pk}" in r["Location"]
    assert ClassGroup.objects.get(name="TT New").parent == world["a"]
    assert "TT New" in kids(world["a"])
    client.post(URL, {"_action": "add_child", "kind": "leaf", "parent": world["a"].pk, "name": "TT Lens"})
    assert AssetClass.objects.get(name="TT Lens").group == world["a"]
    assert 'name="name"' in client.get(f"{URL}?add={world['a'].pk}").content.decode()


def test_add_child_duplicate_shows_message(client, world):
    login(client)
    r = client.post(URL, {"_action": "add_child", "kind": "group", "parent": world["top"].pk, "name": "TT A"})
    assert r.status_code == 200 and "already exists" in r.content.decode()
    assert ClassGroup.objects.filter(name="TT A").count() == 1
    assert client.post(URL, {"_action": "add_child", "kind": "leaf", "parent": "", "name": "x"}).status_code == 400


def test_edit_cell_of_group_and_class(client, world):
    login(client)
    r = client.post(URL, {"_action": "cell", "kind": "group", "pk": world["a"].pk, "field": "name", "name": "TT A2"}, **AJAX)
    assert r.json()["ok"]
    r = client.post(URL, {"_action": "cell", "kind": "leaf", "pk": world["k"].pk, "field": "requires_barcode", "requires_barcode": "on"}, **AJAX)
    assert r.json()["ok"]
    world["k"].refresh_from_db()
    assert world["k"].requires_barcode
    r = client.post(URL, {"_action": "cell", "kind": "group", "pk": world["a"].pk, "field": "name", "name": "TT B"}, **AJAX)
    assert r.status_code == 422
    assert client.post(URL, {"_action": "cell", "kind": "group", "pk": world["a"].pk, "field": "order", "order": 3}).status_code == 400


def test_reorder_siblings_one_audit_entry(client, world):
    login(client)
    r = client.post(URL, {"_action": "reorder", "parent": world["top"].pk, "ids": f"{world['b'].pk},{world['a'].pk}"}, **AJAX)
    assert r.json()["ok"]
    assert kids(world["top"]) == ["TT B", "TT A"]
    assert AuditEntry.objects.filter(model="core.ClassGroup", object_id="order").count() == 1


def test_reorder_across_parents_is_refused(client, world):
    login(client)
    ids = f"{world['a'].pk},{world['b'].pk},{world['c'].pk}"
    r = client.post(URL, {"_action": "reorder", "parent": world["top"].pk, "ids": ids}, **AJAX)
    assert r.status_code == 422
    assert kids(world["top"]) == ["TT A", "TT B"] and kids(world["b"]) == ["TT C"]


def test_step_buttons_reorder_siblings(client, world):
    login(client)
    client.post(URL, {"_action": "move", "pk": world["b"].pk, "dir": "up"})
    assert kids(world["top"]) == ["TT B", "TT A"]


def test_move_to_shows_impact_then_confirm_moves(client, world):
    login(client)
    html = client.get(f"{URL}?move=g{world['a'].pk}&to={world['other'].pk}").content.decode()
    assert "Classes moved: 1" in html and "Confirm move" in html
    assert world["a"].parent == world["top"]
    r = client.post(URL, {"_action": "move_to", "kind": "group", "pk": world["a"].pk, "to": world["other"].pk})
    assert r.status_code == 302
    world["a"].refresh_from_db()
    assert world["a"].parent == world["top"]  # no confirm, no move
    r = client.post(URL, {"_action": "move_to", "kind": "group", "pk": world["a"].pk, "to": world["other"].pk, "confirm": "1"})
    world["a"].refresh_from_db()
    assert world["a"].parent == world["other"]


def test_move_class_to_another_group_and_top_level_group(client, world):
    login(client)
    client.post(URL, {"_action": "move_to", "kind": "leaf", "pk": world["k"].pk, "to": world["c"].pk, "confirm": "1"})
    world["k"].refresh_from_db()
    assert world["k"].group == world["c"]
    client.post(URL, {"_action": "move_to", "kind": "group", "pk": world["b"].pk, "to": "", "confirm": "1"})
    world["b"].refresh_from_db()
    assert world["b"].parent is None


def test_move_cycle_is_refused(client, world):
    login(client)
    html = client.get(f"{URL}?move=g{world['top'].pk}&to={world['c'].pk}").content.decode()
    assert "Confirm move" not in html
    r = client.post(URL, {"_action": "move_to", "kind": "group", "pk": world["top"].pk, "to": world["c"].pk, "confirm": "1"}, **AJAX)
    assert r.status_code == 422
    world["top"].refresh_from_db()
    assert world["top"].parent is None
    # the offered parents never include the node or anything under it
    page = client.get(f"{URL}?move=g{world['top'].pk}").content.decode()
    target = re.search(r'<select name="to">(.*?)</select>', page, re.S).group(1)  # the parent picker only
    assert f'<option value="{world["c"].pk}"' not in target


def test_move_name_clash_is_refused(client, world):
    login(client)
    ClassGroup.objects.create(name="TT A", parent=world["other"])
    r = client.post(URL, {"_action": "move_to", "kind": "group", "pk": world["a"].pk, "to": world["other"].pk, "confirm": "1"}, **AJAX)
    assert r.status_code == 422


def test_delete_group_refused_when_used_and_allowed_when_empty(client, world):
    login(client)
    r = client.post(URL, {"_action": "delete", "kind": "group", "pk": world["a"].pk}, **AJAX)
    assert r.status_code == 422 and ClassGroup.objects.filter(pk=world["a"].pk).exists()
    r = client.post(URL, {"_action": "delete", "kind": "group", "pk": world["c"].pk}, **AJAX)
    assert r.json()["ok"] and not ClassGroup.objects.filter(pk=world["c"].pk).exists()


def test_viewer_sees_no_controls_and_cannot_post(client, world):
    login(client, "Viewer")
    html = client.get(URL).content.decode()
    assert "Add child" not in html and "Move to..." not in html and "drag-handle" not in html
    for body in ({"_action": "add_child", "kind": "group", "parent": "", "name": "Z"},
                 {"_action": "reorder", "parent": "", "ids": ""},
                 {"_action": "move_to", "kind": "group", "pk": world["a"].pk, "to": "", "confirm": "1"},
                 {"_action": "delete", "kind": "group", "pk": world["c"].pk}):
        assert client.post(URL, body).status_code == 403
    assert client.get(f"{URL}?move=g{world['a'].pk}").status_code == 403
