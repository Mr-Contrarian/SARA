"""Stage 4c-2 section 2: client asset ID import, and the client asset ID uniqueness rule."""
import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

from sara.core.fields import clean_values
from sara.core.models import Asset, Field
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.reference_import import assetids as ai
from sara.modules.reference_import.models import AssetIdColumnMapping
from sara.modules.register_import import api as reader
from sara.modules.register_import.tests.xlsx import workbook

pytestmark = pytest.mark.django_db

HEAD = ["Client ID", "Barcode", "Site Ref"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def keys():
    out = {}
    for role, label in (("client_asset_id", "Client asset ID"), ("barcode", "Barcode"), ("site_ref", "Site asset ref")):
        f = Field.objects.filter(role=role, active=True).first() or Field.objects.create(
            label=label, type="text", role=role, audience="customer")
        out[role] = f.key
    return out


def asset(site, barcode=None, ref=None, cid=None):
    k = keys()
    values = {"description": "x"}
    for role, v in (("barcode", barcode), ("site_ref", ref), ("client_asset_id", cid)):
        if v:
            values[k[role]] = v
    return make_asset(site, values=values)


def preview_of(rows, client, site=None, head=HEAD):
    sd = reader.read(workbook([head, *rows]), "Register", 1)
    cols = ai.guess_columns(sd.headings)
    return ai.build_preview(ai.parse(sd, cols), client.pk, site.pk if site else None)


def by_number(p):
    return {r.number: r for r in p.rows}


def stored(a):
    a.refresh_from_db()
    return a.values.get(keys()["client_asset_id"])


def test_match_by_barcode_then_site_ref_and_buckets():
    site = make_site()
    a1 = asset(site, barcode="B1")
    a2 = asset(site, ref="R2")
    a3 = asset(site, barcode="B3", cid="OLD")
    a4 = asset(site, barcode="B4", cid="SAME")
    p = preview_of([["N1", "B1", None], ["N2", None, "R2"], ["N3", "B3", None], ["SAME", "B4", None],
                    ["N5", "NOPE", None], [None, "B1", None]], site.client, site)
    r = by_number(p)
    assert [r[n].bucket for n in (2, 3, 4, 5, 6)] == [ai.SET, ai.SET, ai.CHANGE, ai.SAME, ai.NOT_FOUND]
    assert p.skipped == 1 and r[2].asset_id == a1.pk and r[3].asset_id == a2.pk
    assert r[4].old_id == "OLD"
    counts = ai.apply(p, site.client.pk, set())
    assert (counts["set"], counts["changed"], counts["left_unchanged"]) == (2, 0, 1)
    assert stored(a1) == "N1" and stored(a2) == "N2" and stored(a3) == "OLD" and stored(a4) == "SAME"


def test_changed_only_when_ticked():
    site = make_site()
    a = asset(site, barcode="B3", cid="OLD")
    p = preview_of([["NEW", "B3", None]], site.client)
    ai.apply(p, site.client.pk, {2})
    assert stored(a) == "NEW"


def test_barcode_and_ref_pointing_at_different_assets_is_conflict():
    site = make_site()
    asset(site, barcode="B1")
    asset(site, ref="R1")
    p = preview_of([["X", "B1", "R1"]], site.client, site)
    assert p.rows[0].bucket == ai.CONFLICT and ai.apply(p, site.client.pk, set())["set"] == 0


def test_same_id_on_two_assets_in_file_and_held_by_other_asset_refused():
    site = make_site()
    asset(site, barcode="B1")
    asset(site, barcode="B2")
    held = asset(site, barcode="B9", cid="TAKEN")
    asset(site, barcode="B3")
    p = preview_of([["DUP", "B1", None], ["DUP", "B2", None], ["TAKEN", "B3", None]], site.client)
    r = by_number(p)
    assert r[2].bucket == r[3].bucket == ai.DUPLICATE and "rows 2, 3" in r[2].why
    assert r[4].bucket == ai.DUPLICATE and held.asset_ref in r[4].why
    assert ai.apply(p, site.client.pk, set())["set"] == 0


def test_same_id_on_a_second_client_is_fine_but_not_on_the_same_client():
    site = make_site()
    other = asset(make_site(), barcode="B1", cid="SHARED")
    mine = asset(site, barcode="B1")
    p = preview_of([["SHARED", "B1", None]], site.client)
    assert p.rows[0].bucket == ai.SET
    ai.apply(p, site.client.pk, set())
    assert stored(mine) == stored(other) == "SHARED"
    cls = mine.asset_class
    with pytest.raises(ValidationError, match="already used by"):
        clean_values(cls, {keys()["client_asset_id"]: "SHARED"}, client_id=site.client.pk,
                     asset_id=asset(site, barcode="B7").pk)


def test_number_cells_and_removed_assets():
    site = make_site()
    gone = asset(site, barcode="B1")
    Asset.objects.filter(pk=gone.pk).update(status=Asset.Status.REMOVED)
    a = asset(site, barcode="B2")
    p = preview_of([[1234.0, "B1", None], [5678.0, "B2", None]], site.client)
    r = by_number(p)
    assert r[2].bucket == ai.NOT_FOUND and r[3].client_id == "5678"
    ai.apply(p, site.client.pk, set())
    assert stored(a) == "5678"


def test_site_column_and_ambiguity_and_mapping_rules():
    site, other = make_site(), make_site()
    other.client = site.client
    other.save()
    asset(site, ref="R1")
    asset(other, ref="R1")
    p = preview_of([["A", "R1", site.code], ["B", "R1", other.code], ["C", "R1", "Nowhere"]], site.client,
                   head=["Client ID", "Site Ref", "Site"])
    assert [r.bucket for r in p.rows] == [ai.SET, ai.SET, ai.NOT_FOUND]
    assert ai.mapping_problem({"client_asset_id": "a", "site_ref": "b"}, None) == ai.NEEDS_SITE
    assert ai.mapping_problem({"client_asset_id": "a"}, None) == ai.NEEDS
    assert ai.mapping_problem({"client_asset_id": "a", "barcode": "b"}, None) == ""


def test_saved_column_choices_are_reused():
    site = make_site()
    ai.save_columns(site.client.pk, {"client_asset_id": "Their Number", "barcode": "Tag"})
    assert AssetIdColumnMapping.objects.filter(client=site.client).count() == 4
    got = ai.guess_columns(["Their Number", "Tag", "Other"], site.client.pk)
    assert got["client_asset_id"] == "Their Number" and got["barcode"] == "Tag"


def _user(group="Coordinator"):
    u = get_user_model().objects.create_user(f"u{group}")
    u.groups.add(Group.objects.get(name=group))
    return u


def test_screen_end_to_end_and_permission(client):
    site = make_site()
    a = asset(site, barcode="B1")
    data = workbook([HEAD, ["N1", "B1", None]])
    client.force_login(get_user_model().objects.create_user("nobody"))
    assert client.get("/reference-import/asset-ids/").status_code == 403
    client.force_login(_user())
    resp = client.post("/reference-import/asset-ids/", {"client": site.client.pk,
                                                        "file": SimpleUploadedFile("ids.xlsx", data)})
    url = resp["Location"]
    post = {"columns_posted": "1", "client": site.client.pk, "sheet": "Register", "heading_row": 1,
            "col_client_asset_id": "Client ID", "col_barcode": "Barcode"}
    page = client.post(url, {**post, "action": "preview"}).content.decode()
    assert "Will set" in page and stored(a) is None
    assert ai.NEEDS in client.post(url, {**post, "col_client_asset_id": "", "action": "preview"}).content.decode()
    assert stored(a) is None
    resp = client.post(url, {**post, "action": "apply"})
    assert resp.status_code == 302 and stored(a) == "N1"
    assert "1 set" in client.get(resp["Location"]).content.decode()


def test_apply_audits_each_asset_and_changes_nothing_else():
    from sara.core.models import AuditEntry

    site = make_site()
    a1 = asset(site, barcode="B1")
    a2 = asset(site, ref="R2")
    untouched = asset(site, barcode="B9")
    before = {a.pk: (a.status, a.location_id, a.asset_class_id, a.asset_ref) for a in (a1, a2)}
    AuditEntry.objects.all().delete()
    p = preview_of([["N1", "B1", None], ["N2", None, "R2"]], site.client, site)
    ai.apply(p, site.client.pk, set())
    entries = AuditEntry.objects.filter(model="core.Asset")
    assert sorted(e.object_id for e in entries) == sorted([str(a1.pk), str(a2.pk)])
    key = keys()["client_asset_id"]
    for e in entries:
        assert e.action == "update" and e.after["values"][key] in ("N1", "N2") and key not in (e.before["values"] or {})
        changed = {k for k in e.after if e.after[k] != e.before.get(k) and k != "updated_at"}
        assert changed == {"values"}, changed
    for a in (a1, a2):
        a.refresh_from_db()
        assert (a.status, a.location_id, a.asset_class_id, a.asset_ref) == before[a.pk]
    assert not AuditEntry.objects.filter(model="core.Asset", object_id=str(untouched.pk)).exists()
