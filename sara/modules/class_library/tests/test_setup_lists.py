"""Stage 4b-1 sections 2.2 to 2.4: Fields, Value lists (groups, items) and Frequencies on the shell."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import ClassGroup, Field, Frequency, ValueList, ValueListGroup, ValueListItem

pytestmark = pytest.mark.django_db


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"u-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)


@pytest.fixture
def vgroup():
    return ValueListGroup.objects.create(name="SL Group", order=900)


@pytest.fixture
def vlist(vgroup):
    return ValueList.objects.create(group=vgroup, key="sl-list", name="SL List")


def post(client, url, **data):
    return client.post(url, data)


# ---- fields ----

def test_fields_list_add_and_duplicate_key(client):
    login(client)
    url = "/class-library/fields/"
    assert "Fields" in client.get(url).content.decode()
    r = post(client, url, _action="add", key="sl-lens", label="Lens", type="text", audience="customer")
    assert r.status_code == 302
    f = Field.objects.get(key="sl-lens")
    assert f.order > 0
    r = post(client, url, _action="add", key="sl-lens", label="Lens 2", type="text", audience="customer")
    assert r.status_code == 200 and "already exists" in r.content.decode()


def test_field_edit_in_place_and_refused_value(client):
    login(client)
    url = "/class-library/fields/"
    f = Field.objects.create(key="sl-f", label="F", type="text", audience="customer")
    assert post(client, url, _action="cell", pk=f.pk, field="label", label="Renamed").status_code == 302
    f.refresh_from_db()
    assert f.label == "Renamed"
    r = client.post(url, {"_action": "cell", "pk": f.pk, "field": "type", "type": "list"},
                    HTTP_X_REQUESTED_WITH="fetch")
    assert r.status_code in (200, 422) and not r.json()["ok"]
    f.refresh_from_db()
    assert f.type == "text"


def test_field_restricted_to_a_subsystem(client):
    login(client)
    url = "/class-library/fields/"
    top = ClassGroup.objects.create(name="SL Sub", order=901)
    vl = ValueList.objects.create(group=ValueListGroup.objects.create(name="SL G2"), key="sl-vl", name="V")
    r = client.post(url, {"_action": "add", "key": "sl-pick", "label": "Pick", "type": "list",
                          "value_list": vl.pk, "audience": "customer", "applies_to_groups": [top.pk]})
    assert r.status_code == 302
    f = Field.objects.get(key="sl-pick")
    assert list(f.applies_to_groups.all()) == [top]
    assert "SL Sub" in client.get(url).content.decode()


def test_field_reorder(client):
    login(client)
    url = "/class-library/fields/"
    ids = list(Field.objects.values_list("pk", flat=True))
    new = list(reversed(ids))
    r = client.post(url, {"_action": "reorder", "ids": ",".join(map(str, new))}, HTTP_X_REQUESTED_WITH="fetch")
    assert r.status_code == 200
    assert list(Field.objects.values_list("pk", flat=True)) == new


def test_fields_viewer_read_only(client):
    login(client, "Viewer")
    url = "/class-library/fields/"
    assert client.get(url).status_code == 200
    assert post(client, url, _action="add", key="sl-x", label="X", type="text", audience="customer").status_code == 403


# ---- value lists ----

def test_value_lists_add_edit_retire(client, vgroup):
    login(client)
    url = "/class-library/value-lists/"
    assert post(client, url, _action="add", group=vgroup.pk, key="sl-new", name="New").status_code == 302
    vl = ValueList.objects.get(key="sl-new")
    assert post(client, url, _action="cell", pk=vl.pk, field="name", name="Newer").status_code == 302
    vl.refresh_from_db()
    assert vl.name == "Newer"
    # key is not editable
    assert post(client, url, _action="cell", pk=vl.pk, field="key", key="other").status_code == 400
    post(client, url, _action="retire", pk=vl.pk)
    vl.refresh_from_db()
    assert not vl.active
    post(client, url, _action="restore", pk=vl.pk)
    vl.refresh_from_db()
    assert vl.active


def test_value_lists_shows_item_count_link(client, vlist):
    login(client)
    ValueListItem.objects.create(value_list=vlist, value="a", order=1)
    html = client.get("/class-library/value-lists/").content.decode()
    assert f"/class-library/value-lists/{vlist.pk}/" in html and "1 item(s)" in html


def test_value_list_groups_add_reorder_delete(client, vgroup):
    login(client)
    url = "/class-library/value-lists/groups/"
    post(client, url, _action="add", name="SL Group B")
    b = ValueListGroup.objects.get(name="SL Group B")
    assert b.order > 0
    post(client, url, _action="delete", pk=b.pk)
    assert not ValueListGroup.objects.filter(pk=b.pk).exists()
    # a group holding lists is not deleted
    ValueList.objects.create(group=vgroup, key="sl-held", name="Held")
    r = post(client, url, _action="delete", pk=vgroup.pk)
    assert ValueListGroup.objects.filter(pk=vgroup.pk).exists() and r.status_code in (302, 422)


def test_items_add_reorder_retire_three_items(client, vlist):
    login(client)
    url = f"/class-library/value-lists/{vlist.pk}/"
    for v in ("one", "two", "three"):
        assert post(client, url, _action="add", value=v).status_code == 302
    items = list(vlist.items.all())
    assert [i.value for i in items] == ["one", "two", "three"]
    new = [items[2].pk, items[0].pk, items[1].pk]
    r = client.post(url, {"_action": "reorder", "ids": ",".join(map(str, new))}, HTTP_X_REQUESTED_WITH="fetch")
    assert r.status_code == 200
    assert [i.value for i in vlist.items.all()] == ["three", "one", "two"]
    post(client, url, _action="retire", pk=items[0].pk)
    items[0].refresh_from_db()
    assert items[0].retired_at is not None and "Retired" in client.get(url).content.decode()
    post(client, url, _action="restore", pk=items[0].pk)
    items[0].refresh_from_db()
    assert items[0].retired_at is None
    assert post(client, url, _action="add", value="one").status_code == 200  # duplicate refused


def test_items_of_unknown_list_404(client):
    login(client)
    assert client.get("/class-library/value-lists/999999/").status_code == 404


# ---- frequencies ----

def test_frequencies_add_edit_delete(client):
    login(client)
    url = "/class-library/frequencies/"
    assert post(client, url, _action="add", code="SL7M", months=7).status_code == 302
    f = Frequency.objects.get(code="SL7M")
    assert post(client, url, _action="cell", pk=f.pk, field="months", months=8).status_code == 302
    f.refresh_from_db()
    assert f.months == 8
    r = post(client, url, _action="add", code="SL7M", months=9)
    assert r.status_code == 200 and "already exists" in r.content.decode()
    post(client, url, _action="delete", pk=f.pk)
    assert not Frequency.objects.filter(pk=f.pk).exists()


def test_frequencies_viewer_cannot_add(client):
    login(client, "Viewer")
    assert post(client, "/class-library/frequencies/", _action="add", code="SL9M", months=9).status_code == 403


def test_field_move_up_and_down_gives_a_distinct_sequence_and_the_layout_follows(client):
    """4a8 A7: the Fields screen's move buttons set one distinct order, and new layouts list fields in it."""
    login(client)
    Field.objects.update(order=0)  # the old tied state
    url = "/class-library/fields/"
    first, second = list(Field.objects.order_by("order", "key").values_list("pk", flat=True))[:2]
    assert client.post(url, {"_action": "move", "pk": second, "dir": "up"}).status_code == 302
    orders = list(Field.objects.values_list("order", flat=True))
    assert len(set(orders)) == len(orders)
    assert list(Field.objects.order_by("order").values_list("pk", flat=True))[:2] == [second, first]


def test_capture_rule_is_a_field_setting_and_needs_a_class_code_role(client):
    """4a12 A1: the second choice of `Capture on site when blank`, refused (with why) for a field with no such role."""
    from sara.modules.class_library.screens import FIELDS

    login(client)
    assert "capture_rule" in FIELDS.editable and "capture_rule" in [c.key for c in FIELDS.columns]
    f = Field.objects.create(key="sl-lens2", label="Lens", type="text", audience="customer")
    url = "/class-library/fields/"
    r = client.post(url, {"_action": "cell", "pk": f.pk, "field": "capture_rule", "capture_rule": "required"},
                    HTTP_X_REQUESTED_WITH="fetch")
    assert not r.json()["ok"] and "role" in str(r.json())
    f.refresh_from_db()
    assert f.capture_rule == "every"
    barcode = Field.objects.get(role="barcode", active=True)
    client.post(url, {"_action": "cell", "pk": barcode.pk, "field": "capture_rule", "capture_rule": "required"},
                HTTP_X_REQUESTED_WITH="fetch")
    barcode.refresh_from_db()
    assert barcode.capture_rule == "required"
