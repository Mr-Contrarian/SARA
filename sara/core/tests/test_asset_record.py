"""Stage 4b-2 fix 2: the asset record's Defects, Move to... and Retire / Replace (core only; History and the rule
impact are tested in the modules that provide them)."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from sara.core.models import Asset, AssetClass, AuditEntry, ClassGroup, Defect, Location, SeverityLevel, SeverityScale
from sara.core.tests.helpers import make_asset

pytestmark = pytest.mark.django_db


def login(client, role="Admin"):
    user = get_user_model().objects.create_user(f"rec-{role}", password="***")
    user.groups.add(Group.objects.get(name=role))
    client.force_login(user)
    return user


def test_record_lists_defects_with_severity_category_status(client):
    login(client)
    a = make_asset()
    level = SeverityLevel.objects.create(scale=SeverityScale.objects.create(name="Rec scale"), rank=1, name="Major-X")
    Defect.objects.create(asset=a, description="Lens cracked", severity=level, category="Optics-Y")
    html = client.get(f"/contracts/assets/{a.pk}/").content.decode()
    panel = html.split('data-panel="defects"')[1].split("</section>")[0]
    for text in ("Lens cracked", "Major-X", "Optics-Y", "Open"):
        assert text in panel


def test_record_has_every_panel_and_the_actions(client):
    login(client)
    a = make_asset()
    html = client.get(f"/contracts/assets/{a.pk}/").content.decode()
    for key in ("details", "history", "defects", "audit"):
        assert f'data-panel="{key}"' in html
    for href in ("/move/", "/replace/", "/status/removed/"):
        assert href in html


def test_move_shows_impact_then_confirm_moves_contents_and_audits(client):
    user = login(client)
    from sara.core.fields import field_for_role

    box = make_asset(asset_class=AssetClass.objects.create(group=ClassGroup.objects.get(name="CCTV"), name="Rec box",
                                                           container=True),
                     values={field_for_role("barcode").key: "BOX-1"})
    child = make_asset(site=box.site, parent=box)
    dest = Location.objects.create(site=box.site, level1="Dest")
    url = f"/contracts/assets/{box.pk}/move/"
    page = client.get(url, {"to": dest.pk}).content.decode()
    assert "Impact" in page and "Confirm move" in page and "<strong>2</strong>" in page
    box.refresh_from_db()
    assert box.location_id != dest.pk  # showing the impact moves nothing
    assert client.post(url, {"to": dest.pk}).status_code == 302
    box.refresh_from_db()
    child.refresh_from_db()
    assert box.location_id == dest.pk and child.location_id == dest.pk
    entry = AuditEntry.objects.filter(model="core.Asset", object_id=str(child.pk), action="update").latest("pk")
    assert entry.user_id == user.pk and entry.after["location_id"] == dest.pk != entry.before["location_id"]


def test_move_refuses_a_location_of_another_site(client):
    login(client)
    a = make_asset()
    other = Location.objects.create(site=make_asset().site, level1="Far")
    client.post(f"/contracts/assets/{a.pk}/move/", {"to": other.pk})
    a.refresh_from_db()
    assert a.location_id != other.pk


def test_replace_sets_replaced_by_and_status_never_deletes(client):
    login(client)
    old = make_asset()
    new = make_asset(site=old.site)
    page = client.get(f"/contracts/assets/{old.pk}/replace/")
    assert page.status_code == 200 and new.asset_ref in page.content.decode()
    r = client.post(f"/contracts/assets/{old.pk}/status/replaced/", {"replaced_by_ref": new.asset_ref})
    assert r.status_code == 302
    old.refresh_from_db()
    assert old.status == Asset.Status.REPLACED and old.replaced_by_id == new.pk
    assert Asset.objects.filter(pk=old.pk).exists()
    html = client.get(f"/contracts/assets/{old.pk}/").content.decode()
    assert "Move to..." not in html  # no actions on a replaced asset


def test_replace_needs_another_asset_on_the_same_site(client):
    login(client)
    old = make_asset()
    stranger = make_asset()
    client.post(f"/contracts/assets/{old.pk}/status/replaced/", {"replaced_by_ref": stranger.asset_ref})
    old.refresh_from_db()
    assert old.status == Asset.Status.ACTIVE


def test_viewer_sees_no_change_actions(client):
    login(client, "Viewer")
    a = make_asset()
    html = client.get(f"/contracts/assets/{a.pk}/").content.decode()
    assert "Move to..." not in html and "Replace" not in html
    assert client.get(f"/contracts/assets/{a.pk}/replace/").status_code in (302, 403)
