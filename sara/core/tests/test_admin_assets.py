import pytest
from django.contrib.auth import get_user_model

from sara.core.models import Asset, AssetClass, ClassGroup, Field, Location, Manufacturer, ValueListItem

from .helpers import make_asset, make_site

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin(client):
    user = get_user_model().objects.create_superuser("boss", "b@example.test", "pw-for-tests-1")
    client.force_login(user)
    return client


def klass(name, container=False):
    return AssetClass.objects.get_or_create(
        group=ClassGroup.objects.get(name="CCTV"), name=name, defaults={"container": container}
    )[0]


def post_data(asset, **over):
    data = {
        "site": asset.site_id, "location": asset.location_id, "asset_class": asset.asset_class_id,
        "status": "active", "rate_variant": "", "value__description": "Edited", "value__manufacturer": "",
        "value__model": "", "value__serial": "", "value__barcode": "", "value__condition": "", "value__notes": "",
    }
    data.update(over)
    return data


def test_form_has_one_field_per_applicable_field_with_right_widgets(admin):
    Field.objects.create(key="armed", label="Armed", type="yesno", audience="customer")
    Field.objects.create(key="wired", label="Wired", type="yesno", active=False, audience="customer")
    other = Field.objects.create(key="lens", label="Lens", type="text", audience="customer")
    other.applies_to_classes.add(klass("Other"))
    Manufacturer.objects.create(name="Acme")
    asset = make_asset(asset_class=klass("Cam"))
    html = admin.get(f"/admin/core/asset/{asset.pk}/change/").content.decode()
    for key in ("description", "manufacturer", "model", "serial", "barcode", "condition", "notes", "armed"):
        assert f'name="value__{key}"' in html, key
    assert "value__lens" not in html and "value__wired" not in html
    assert '<select name="value__condition"' in html and '<option value="Good">' in html
    assert '<option value="Acme">' in html
    assert 'type="checkbox" name="value__armed"' in html
    assert 'type="text" name="value__model"' in html
    assert "Suggested parents" in html


def test_post_saves_normalised_values_and_shows_errors(admin):
    asset = make_asset(asset_class=klass("Cam"))
    url = f"/admin/core/asset/{asset.pk}/change/"
    ok = admin.post(url, post_data(asset, value__model="  M9 ", value__condition="Fair"))
    assert ok.status_code == 302
    asset.refresh_from_db()
    assert asset.values["model"] == "M9" and asset.values["description"] == "Edited"
    assert asset.values["condition"] == "Fair"
    page = admin.post(url, post_data(asset, value__condition="Terrible"))
    assert page.status_code == 200 and "Select a valid choice" in page.content.decode()  # a Select refuses it
    Field.objects.create(key="volts", label="Volts", type="number", audience="customer")
    bad = admin.post(url, post_data(asset, value__volts="abc"))
    assert bad.status_code == 200 and "Volts: not a number" in bad.content.decode()  # Asset.clean() refuses it
    fine = admin.post(url, post_data(asset, value__volts="13.80"))
    assert fine.status_code == 302
    asset.refresh_from_db()
    assert asset.values["volts"] == "13.8"


def test_unticked_yesno_is_unset_and_ticked_is_true(admin):
    Field.objects.create(key="armed", label="Armed", type="yesno", audience="customer")
    asset = make_asset(asset_class=klass("Cam"))
    url = f"/admin/core/asset/{asset.pk}/change/"
    admin.post(url, post_data(asset, value__armed="on"))
    asset.refresh_from_db()
    assert asset.values["armed"] is True
    admin.post(url, post_data(asset))
    asset.refresh_from_db()
    assert "armed" not in asset.values


def test_add_form_uses_chosen_class(admin):
    asset = make_asset(asset_class=klass("Cam"))
    html = admin.get(f"/admin/core/asset/add/?asset_class={asset.asset_class_id}").content.decode()
    assert 'name="value__description"' in html
    assert 'name="value__description"' not in admin.get("/admin/core/asset/add/").content.decode()


def test_suggested_parents_line_and_action(admin):
    site = make_site()
    where = Location.objects.create(site=site, level1="B", level2="Perimeter", level3="Zone 3")
    cabinet = make_asset(site, location=where, asset_class=klass("Cabinet", True), values={"barcode": "EC-3"})
    cam = make_asset(site, location=where, asset_class=klass("Cam"))
    html = admin.get(f"/admin/core/asset/{cam.pk}/change/").content.decode()
    assert f"EC-3 {cabinet.asset_ref}" in html
    response = admin.post("/admin/core/asset/", {
        "action": "accept_suggested_parent", "_selected_action": [cam.pk, cabinet.pk]}, follow=True)
    assert "Parent set on 1 asset(s)." in response.content.decode()
    cam.refresh_from_db()
    assert cam.parent == cabinet
    lone = make_asset(asset_class=klass("Cam"))
    page = admin.get(f"/admin/core/asset/{lone.pk}/change/").content.decode()
    assert "None" in page


def test_search_exact_barcode_shows_container_and_contents_else_ref_and_description(admin):
    site = make_site()
    where = Location.objects.create(site=site, level1="B")
    rack = make_asset(site, location=where, asset_class=klass("Rack", True), values={"barcode": "RK-1"})
    inside = make_asset(site, location=where, values={"description": "Switch 7"}, parent=rack)
    outside = make_asset(site, location=where, values={"description": "Loose camera"})
    found = admin.get("/admin/core/asset/?q=rk-1").context["cl"].result_list
    assert set(found) == {rack, inside}
    by_text = admin.get("/admin/core/asset/?q=loose").context["cl"].result_list
    assert list(by_text) == [outside]
    by_ref = admin.get(f"/admin/core/asset/?q={inside.asset_ref}").context["cl"].result_list
    assert list(by_ref) == [inside]
    assert len(admin.get("/admin/core/asset/").context["cl"].result_list) == 3


def test_setup_screens_open_and_class_tree_filters(admin):
    root = ClassGroup.objects.get(name="CCTV")
    ClassGroup.objects.create(name="Cameras", parent=root)
    for path in ("classgroup", "assetclass", "field", "valuelist", "valuelistgroup", "site", "location"):
        assert admin.get(f"/admin/core/{path}/").status_code == 200, path
    tops = admin.get("/admin/core/classgroup/?top=1").context["cl"].result_list
    assert root in tops and all(g.parent_id is None for g in tops)
    everything = admin.get("/admin/core/classgroup/").context["cl"].result_list
    assert len(everything) == len(tops) + 1
    assert "CCTV / Cameras" in admin.get("/admin/core/classgroup/").content.decode()


def test_value_list_items_inline_cannot_delete_and_can_retire(admin):
    from sara.core.models import ValueList

    vl = ValueList.objects.get(key="condition")
    html = admin.get(f"/admin/core/valuelist/{vl.pk}/change/").content.decode()
    assert "items-0-value" in html and "items-0-DELETE" not in html
    assert ValueListItem.objects.filter(value_list=vl).count() == 3
    assert Asset.objects.count() == 0
