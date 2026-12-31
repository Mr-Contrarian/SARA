"""Stage 4a4 (timing fix): the bulk paths the register import uses give the same results as the one-at-a-time ones."""
import pytest
from django.core.exceptions import ValidationError

from sara.core.assets import create_asset, create_assets, create_locations
from sara.core.fields import ValueCleaner, clean_values
from sara.core.models import (
    Asset, AssetClass, AuditEntry, ClassGroup, Location, Manufacturer, ManufacturerAlias, next_asset_ref,
    next_asset_refs,
)

from .helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db


def _cam():
    return AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Bulk camera")[0]


def test_next_asset_refs_is_one_block_in_order_and_continues_the_sequence():
    first = next_asset_ref()
    block = next_asset_refs(5)
    assert block == [f"A{int(first[1:]) + i:06d}" for i in range(1, 6)]
    assert next_asset_refs(0) == []
    assert next_asset_ref() == f"A{int(block[-1][1:]) + 1:06d}"


def test_create_locations_and_assets_write_rows_and_audit_entries():
    site = make_site()
    locs = create_locations(site.pk, [("B1", "", "", ""), ("B1", "G", "", "")])
    assert [loc.path() for loc in locs] == [("B1",), ("B1", "G")]
    cls = _cam()
    made = create_assets(
        [(site.pk, locs[0].pk, cls.pk, {"description": "One"}, ""), (site.pk, locs[1].pk, cls.pk, {}, "Large")])
    assert [a.status for a in made] == ["active", "active"] and made[1].rate_variant == "Large"
    assert int(made[1].asset_ref[1:]) == int(made[0].asset_ref[1:]) + 1
    saved = Asset.objects.get(pk=made[0].pk)
    assert saved.values == {"description": "One"} and saved.created_at and saved.updated_at
    entry = AuditEntry.objects.get(model="core.Asset", object_id=str(saved.pk))
    assert entry.action == "create" and entry.before is None and entry.after["asset_ref"] == saved.asset_ref
    assert AuditEntry.objects.filter(model="core.Location", action="create", object_id=str(locs[1].pk)).count() == 1


def test_bulk_audit_entries_carry_the_acting_user(django_user_model):
    user = django_user_model.objects.create_user("bulk_user")
    site = make_site()
    (loc,) = create_locations(site.pk, [("B1", "", "", "")], user=user)
    (asset,) = create_assets([(site.pk, loc.pk, _cam().pk, {}, "")], user=user)
    assert AuditEntry.objects.get(model="core.Asset", object_id=str(asset.pk)).user_id == user.pk
    assert AuditEntry.objects.get(model="core.Location", object_id=str(loc.pk)).user_id == user.pk


def test_the_single_asset_path_is_unchanged():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    asset = create_asset(site.pk, loc.pk, _cam().pk, {"description": "x"})
    assert asset.asset_ref and AuditEntry.objects.filter(model="core.Asset", object_id=str(asset.pk)).exists()


def _messages(cleaner, cls, values):
    with pytest.raises(ValidationError) as err:
        cleaner.clean(cls, values)
    return err.value.messages


def test_bulk_cleaner_gives_the_same_barcode_clash_message_and_ignores_other_clients_and_removed_assets():
    contract = make_contract()
    site = make_site(client=contract.client)
    cls = _cam()
    make_asset(site=site, asset_class=cls, values={"barcode": "ABC-1"})
    gone = make_asset(site=site, asset_class=cls, values={"barcode": "GONE"})
    Asset.objects.filter(pk=gone.pk).update(status="removed")
    other = make_site(contract=make_contract("OTHER"))
    make_asset(site=other, asset_class=cls, values={"barcode": "THEIRS"})
    plain = ValueCleaner(client_id=contract.client_id)
    bulk = ValueCleaner(client_id=contract.client_id, bulk=True)
    assert _messages(bulk, cls, {"barcode": "abc-1"}) == _messages(plain, cls, {"barcode": "abc-1"})
    assert "already used by A" in _messages(bulk, cls, {"barcode": "abc-1"})[0]
    for value in ("GONE", "THEIRS", "NEW"):
        assert bulk.clean(cls, {"barcode": value}) == plain.clean(cls, {"barcode": value}) == {"barcode": value}


def test_bulk_cleaner_with_an_asset_id_excludes_that_asset():
    contract = make_contract()
    cls = _cam()
    asset = make_asset(site=make_site(client=contract.client), asset_class=cls, values={"barcode": "SELF"})
    bulk = ValueCleaner(client_id=contract.client_id, bulk=True)
    assert bulk.clean(cls, {"barcode": "SELF"}, asset_id=asset.pk) == {"barcode": "SELF"}
    assert "already used by" in _messages(bulk, cls, {"barcode": "SELF"})[0]


def test_bulk_cleaner_matches_manufacturer_names_and_aliases_like_clean_values():
    contract = make_contract()
    cls = _cam()
    make = Manufacturer.objects.create(name="Acme Security")
    ManufacturerAlias.objects.create(manufacturer=make, alias="ACME Sec")
    bulk = ValueCleaner(client_id=contract.client_id, bulk=True)
    for text in ("acme security", " ACME SEC ", "Acme Security"):
        assert bulk.clean(cls, {"manufacturer": text}) == clean_values(
            cls, {"manufacturer": text}, client_id=contract.client_id) == {"manufacturer": "Acme Security"}
    assert "is not in list Manufacturers" in _messages(bulk, cls, {"manufacturer": "Nobody"})[0]
