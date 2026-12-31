from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, ClassGroup
from sara.core.tests.helpers import freq, make_contract
from sara.modules.pricing import api, events
from sara.modules.pricing.models import ContractLabourRate, LabourClass, RateLine, WorkType

pytestmark = pytest.mark.django_db


@pytest.fixture
def base():
    contract = make_contract()
    cls = AssetClass.objects.create(group=ClassGroup.objects.get(name="CCTV"), name="Cam")
    return contract, cls


def test_shipped_work_types():
    assert dict(WorkType.objects.values_list("name", "multiplier")) == {
        "Normal": Decimal("1.00"), "After hours": Decimal("1.50"), "Weekend/public holiday": Decimal("2.00")}


def test_service_rate_roundtrip_and_update(base):
    contract, cls = base
    key = dict(contract_id=contract.pk, kind="service", asset_class_id=cls.pk, frequency_id=freq("6M").pk)
    api.set_rate_line(**key, unit_price=Decimal("10"), variant="Small")
    api.set_rate_line(**key, unit_price=Decimal("12.5"), variant="Small")
    assert RateLine.objects.count() == 1
    assert api.find_rate(contract.pk, "service", cls.pk, freq("6M").pk, "Small") == Decimal("12.50")
    assert api.find_rate(contract.pk, "service", cls.pk, freq("6M").pk, "Large") is None
    assert api.list_rate_lines(contract.pk)[0]["variant"] == "Small"


def test_remedial_has_no_frequency_and_service_needs_one(base):
    contract, cls = base
    api.set_rate_line(contract_id=contract.pk, kind="remedial", asset_class_id=cls.pk, unit_price=Decimal("5"))
    assert api.find_rate(contract.pk, "remedial", cls.pk, None) == Decimal("5.00")
    with pytest.raises(ValidationError):
        api.set_rate_line(contract_id=contract.pk, kind="service", asset_class_id=cls.pk, unit_price=Decimal("5"))
    with pytest.raises(ValidationError):
        api.set_rate_line(contract_id=contract.pk, kind="remedial", asset_class_id=cls.pk,
                          frequency_id=freq("6M").pk, unit_price=Decimal("5"))


def test_duplicate_rate_key_refused_in_database(base):
    from django.db import IntegrityError, transaction

    contract, cls = base
    RateLine.objects.create(contract=contract, kind="remedial", asset_class=cls, unit_price=1)
    with pytest.raises(IntegrityError), transaction.atomic():
        RateLine.objects.create(contract=contract, kind="remedial", asset_class=cls, unit_price=2)


def test_labour_roles_and_contract_rates(base):
    contract, _ = base
    role = api.set_labour_role(class_name="K", role_name="Tech", default_rate=Decimal("90"))
    assert api.set_labour_role(class_name="K", role_name="Tech", default_rate=Decimal("95"),
                               min_charge_hours=Decimal("2")) == role
    after = api.set_work_type(name="Night", multiplier=Decimal("1.75"))
    assert api.set_work_type(name="Night", multiplier=Decimal("1.80")) == after
    api.set_contract_labour_rate(contract_id=contract.pk, role_id=role, rate_override=Decimal("100"))
    api.set_contract_labour_rate(contract_id=contract.pk, role_id=role, work_type_id=after,
                                 explicit_rate=Decimal("150"))
    data = api.list_labour(contract.pk)
    assert data["roles"][0]["default_rate"] == Decimal("95.00") and data["roles"][0]["min_charge_hours"] == 2
    assert {(r["work_type"], r["explicit_rate"], r["rate_override"]) for r in data["contract_rates"]} == {
        (None, None, Decimal("100.00")), ("Night", Decimal("150.00"), None)}


def test_contract_rate_needs_exactly_one_rate(base):
    contract, _ = base
    role = api.set_labour_role(class_name="K", role_name="Tech", default_rate=Decimal("90"))
    for kw in ({}, {"explicit_rate": Decimal("1"), "rate_override": Decimal("2")}):
        with pytest.raises(ValidationError):
            api.set_contract_labour_rate(contract_id=contract.pk, role_id=role, **kw)


def test_one_contract_rate_per_role_and_band_including_all_bands(base):
    contract, _ = base
    role = api.set_labour_role(class_name="K", role_name="Tech", default_rate=Decimal("90"))
    api.set_contract_labour_rate(contract_id=contract.pk, role_id=role, rate_override=Decimal("1"))
    api.set_contract_labour_rate(contract_id=contract.pk, role_id=role, rate_override=Decimal("2"))
    assert ContractLabourRate.objects.count() == 1


def test_delete_labour_class(base):
    api.set_labour_role(class_name="Gone", role_name="R", default_rate=Decimal("1"))
    assert api.delete_labour_class("Gone") == 1 and api.delete_labour_class("Gone") == 0
    assert not LabourClass.objects.filter(name="Gone").exists()


def test_rate_events(base):
    contract, cls = base
    seen = []
    events.rate_line_changed.connect(lambda sender, **kw: seen.append(kw["deleted"]), dispatch_uid="p", weak=False)
    try:
        api.set_rate_line(contract_id=contract.pk, kind="remedial", asset_class_id=cls.pk, unit_price=Decimal("1"))
        RateLine.objects.get().delete()
    finally:
        events.rate_line_changed.disconnect(dispatch_uid="p")
    assert seen == [False, True]


def test_sor_code_set_kept_and_returned(base):
    contract, cls = base
    key = dict(contract_id=contract.pk, kind="service", asset_class_id=cls.pk, frequency_id=freq("6M").pk)
    api.set_rate_line(**key, unit_price=Decimal("10"), sor_code="S-9")
    api.set_rate_line(**key, unit_price=Decimal("11"))  # None leaves the code alone
    found = api.find_rate_line(contract.pk, "service", cls.pk, freq("6M").pk)
    assert found["sor_code"] == "S-9" and found["unit_price"] == Decimal("11.00")
    assert api.list_rate_lines(contract.pk)[0]["sor_code"] == "S-9"
    api.set_rate_line(**key, unit_price=Decimal("11"), sor_code="")
    assert api.find_rate_line(contract.pk, "service", cls.pk, freq("6M").pk)["sor_code"] == ""
