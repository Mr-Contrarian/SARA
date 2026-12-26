import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from sara.core.models import (
    Asset, AssetClass, AssetClassAlias, Contract, Defect, Frequency, Location, Manufacturer, ManufacturerAlias,
    SeverityLevel, SeverityScale, ClassGroup,
)

from .helpers import make_asset, make_contract, make_site

pytestmark = pytest.mark.django_db


def test_shipped_subsystems_and_frequencies():
    assert set(ClassGroup.objects.values_list("name", flat=True)) >= {
        "Intruder Detection", "Access Control", "CCTV", "Intercom", "Fire"}
    assert dict(Frequency.objects.values_list("code", "months")) == {"1M": 1, "3M": 3, "6M": 6, "12M": 12, "60M": 60}


def test_shipped_groups_and_presets():
    assert set(Group.objects.values_list("name", flat=True)) >= {"Admin", "Coordinator", "Viewer"}
    presets = SeverityScale.objects.filter(is_preset=True, contract__isnull=True)
    assert presets.count() == 3
    for scale in presets:
        assert scale.levels.count() >= 3


def test_role_permissions():
    viewer = {p.codename for p in Group.objects.get(name="Viewer").permissions.all()}
    coordinator = {p.codename for p in Group.objects.get(name="Coordinator").permissions.all()}
    admin = {p.codename for p in Group.objects.get(name="Admin").permissions.all()}
    assert all(c.startswith("view_") for c in viewer)
    assert "change_contract" in coordinator and "change_contract" not in viewer
    assert "delete_auditentry" not in coordinator and "view_auditentry" not in coordinator
    assert "view_auditentry" in admin and "delete_auditentry" not in admin
    assert "add_user" in admin and "add_user" not in coordinator


def test_location_blank_level_area_and_uniqueness():
    site = make_site()
    Location.objects.create(site=site, level1="A")
    with pytest.raises(IntegrityError), transaction.atomic():
        Location.objects.create(site=site, level1="A")
    Location.objects.create(site=site, level1="A", level2="1")


def test_contract_dates_validated():
    contract = make_contract()
    contract.end_date = contract.start_date.replace(year=2025)
    with pytest.raises(ValidationError):
        contract.full_clean()


def test_contract_defaults():
    contract = make_contract()
    assert contract.multi_frequency_rule == Contract.MultiFrequencyRule.EACH  # 3b-1 3.5: bill each is the default
    assert contract.require_client_ref is True


def test_asset_ref_format_and_unique():
    a, b = make_asset(), make_asset()
    assert a.asset_ref.startswith("A") and len(a.asset_ref) == 7 and a.asset_ref[1:].isdigit()
    assert a.asset_ref != b.asset_ref


def test_asset_ref_never_reused_after_delete():
    a = make_asset()
    ref = a.asset_ref
    a.delete()
    b = make_asset()
    assert int(b.asset_ref[1:]) > int(ref[1:])
    assert b.asset_ref != ref


def test_asset_ref_kept_on_resave():
    a = make_asset()
    ref = a.asset_ref
    a.description = "changed"
    a.save()
    assert Asset.objects.get(pk=a.pk).asset_ref == ref


def test_asset_location_must_match_site():
    other_site = make_site()
    asset = make_asset()
    asset.location = Location.objects.create(site=other_site, level1="Z")
    with pytest.raises(ValidationError):
        asset.full_clean()


def test_alias_rows_listed_per_owner():
    cls = AssetClass.objects.create(group=ClassGroup.objects.first(), name="X")
    AssetClassAlias.objects.create(asset_class=cls, alias="b")
    AssetClassAlias.objects.create(asset_class=cls, alias="a")
    assert cls.alias_list == ["a", "b"]
    maker = Manufacturer.objects.create(name="M")
    ManufacturerAlias.objects.create(manufacturer=maker, alias="m ltd")
    assert maker.alias_list == ["m ltd"]


def test_defect_needs_asset_or_location():
    scale = SeverityScale.objects.filter(is_preset=True).first()
    level = scale.levels.first()
    with pytest.raises(ValidationError):
        Defect(description="d", severity=level).full_clean()
    Defect(description="d", severity=level, asset=make_asset()).full_clean()


def test_severity_scale_one_per_contract_and_preset_has_no_contract():
    contract = make_contract()
    SeverityScale.objects.create(name="One", contract=contract)
    with pytest.raises(IntegrityError), transaction.atomic():
        SeverityScale.objects.create(name="Two", contract=contract)
    with pytest.raises(ValidationError):
        SeverityScale(name="P", is_preset=True, contract=make_contract()).full_clean()


def test_severity_level_order_unique():
    scale = SeverityScale.objects.create(name="S")
    SeverityLevel.objects.create(scale=scale, order=1, name="a")
    with pytest.raises(IntegrityError), transaction.atomic():
        SeverityLevel.objects.create(scale=scale, order=1, name="b")


def test_timestamps_set():
    contract = make_contract()
    assert contract.created_at and contract.updated_at
