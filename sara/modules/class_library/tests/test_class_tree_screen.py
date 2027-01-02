"""Stage 4b-1 section 2: the Class tree screen on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import AssetClass, AssetClassAlias, ClassGroup
from sara.core.tests.helpers import make_asset

pytestmark = pytest.mark.django_db
URL = "/class-library/class-tree/"


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"u-{role}", password="x")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


@pytest.fixture
def tree():
    top = ClassGroup.objects.create(name="CT Top", order=800)
    a = ClassGroup.objects.create(name="CT A", parent=top, order=1)
    b = ClassGroup.objects.create(name="CT B", parent=top, order=2)
    k = AssetClass.objects.create(group=a, name="CT Cam")
    return top, a, b, k


def test_page_in_setup_menu_with_tree(client, tree):
    login(client)
    html = client.get(URL).content.decode()
    assert "CT Cam" in html and "Setup" in html and "Class tree" in html and "Move to..." in html


def test_viewer_sees_page_without_controls(client, tree):
    login(client, "Viewer")
    html = client.get(URL).content.decode()
    assert "CT Cam" in html and "Add child" not in html


def test_side_panel_saves_class_fields_and_aliases(client, tree):
    login(client)
    k = tree[3]
    assert "CT Cam" in client.get(f"{URL}?panel={k.pk}").content.decode()
    r = client.post(URL, {"_action": "panel", "pk": k.pk, "name": "CT Camera", "billable": "on",
                          "container": "on", "requires_barcode": "on", "aliases": "Cam\nDome cam\n"})
    assert r.status_code == 302
    k.refresh_from_db()
    assert k.name == "CT Camera" and k.container and k.requires_barcode
    assert k.alias_list == ["Cam", "Dome cam"]
    client.post(URL, {"_action": "panel", "pk": k.pk, "name": "CT Camera", "billable": "on", "aliases": "Cam"})
    assert k.alias_list == ["Cam"]


def test_alias_clash_with_a_name_is_shown(client, tree):
    login(client)
    other = AssetClass.objects.create(group=tree[2], name="CT Other")
    r = client.post(URL, {"_action": "panel", "pk": tree[3].pk, "name": "CT Cam", "billable": "on", "aliases": "ct other"})
    assert r.status_code == 200 and "already a name or alias" in r.content.decode()
    assert not AssetClassAlias.objects.filter(asset_class=tree[3]).exists()
    assert other.pk


def test_move_impact_counts_assets(client, tree):
    login(client)
    top, a, b, k = tree
    make_asset(asset_class=k)
    html = client.get(f"{URL}?move=l{k.pk}&to={b.pk}").content.decode()
    assert "Assets under it: 1" in html and "Work order rules" in html and "Confirm move" in html
    client.post(URL, {"_action": "move_to", "kind": "leaf", "pk": k.pk, "to": b.pk, "confirm": "1"})
    k.refresh_from_db()
    assert k.group == b


def test_group_move_into_own_child_refused(client, tree):
    login(client)
    top, a, b, k = tree
    r = client.post(URL, {"_action": "move_to", "kind": "group", "pk": top.pk, "to": a.pk, "confirm": "1"})
    assert r.status_code == 302
    top.refresh_from_db()
    assert top.parent is None


def test_delete_group_holding_a_class_is_refused(client, tree):
    login(client)
    r = client.post(URL, {"_action": "delete", "kind": "group", "pk": tree[1].pk})
    assert ClassGroup.objects.filter(pk=tree[1].pk).exists() and r.status_code == 302
    assert "cannot be deleted" in client.get(URL).content.decode()
