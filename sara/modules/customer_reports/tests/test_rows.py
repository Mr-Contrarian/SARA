"""The data side of a fill (brief 2, 10.17): values come out as SARA holds them."""
from datetime import date

import pytest

from sara.core.models import ClientClassCode, Defect, SeverityLevel, SeverityScale
from sara.core.tests.helpers import make_asset, make_site, make_contract
from sara.modules.customer_reports import rows

pytestmark = pytest.mark.django_db


def test_register_row_values_and_header():
    contract = make_contract()
    site = make_site(contract)
    a = make_asset(site, values={"description": "Cam one"})
    ClientClassCode.objects.create(client=site.client, asset_class=a.asset_class, code="CC-9")
    data = rows.asset_register(site.pk)
    assert len(data.rows) == 1
    row = data.rows[0]
    assert row["asset_ref"] == a.asset_ref and row["class"] == "Test camera"
    assert row["status"] == "active" and row["client_class_code"] == "CC-9"
    assert row["level1"] == "B1" and row["level2"] == ""
    assert rows.location_path(row) == f"{site.name}-B1"
    assert rows.location_path(row, include_site=False) == "B1"
    assert data.header["site_code"] == site.code and data.header["row_count"] == 1
    assert data.header["work_orders"] == ""  # blank when every value is blank (10.17)
    assert data.header["report_date"] == date.today()


def test_defect_without_asset_falls_back_to_its_location():
    contract = make_contract()
    site = make_site(contract)
    loc = make_asset(site).location
    scale = SeverityScale.objects.create(name="S", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    d = Defect.objects.create(location=loc, description="Cracked", severity=level)
    data = rows.defects({"site_id": site.pk})
    assert [r["defect_id"] for r in data.rows] == [d.pk]
    r = data.rows[0]
    assert r["asset_ref"] == "" and r["description"] == "Cracked" and r["needs_inspection"] == "No"
    assert rows.location_path(r) == f"{site.name}-B1"


def test_unknown_round_is_refused():
    with pytest.raises(rows.ScopeError):
        rows.round_handover(0)


def test_billing_rows_carry_the_quantity_under_qty(monkeypatch):
    from decimal import Decimal
    from sara.core.models import Round
    from sara.modules.billing import api as billing_api
    contract = make_contract()
    site = make_site(contract)
    rnd = Round.objects.create(site=site, contract=contract, period_label="P1")
    line = {"contract_number": "C1", "client_wo": "W1", "contractor_wo": "K1", "asset_ref": "A-1",
            "class_name": "Test camera", "rate_variant": "", "frequency_code": "6M", "qty": Decimal("3"),
            "unit_price": Decimal("10.00"), "total": Decimal("30.00"), "kind": "per_asset"}
    monkeypatch.setattr(billing_api, "lines_for_round", lambda round_id: [line])
    data = rows.billing(rnd.pk)
    assert data.rows[0]["qty"] == Decimal("3") and "quantity" not in data.rows[0]


def test_asset_register_rows_sort_as_the_report_class_name_before_asset_ref():
    """Brief 3: location path, then class name, then asset ref (reports/data.py asset_register)."""
    from sara.core.models import AssetClass, ClassGroup
    site = make_site(make_contract())
    group = ClassGroup.objects.get(name="CCTV")
    zeta = AssetClass.objects.get_or_create(group=group, name="Zeta unit")[0]
    alpha = AssetClass.objects.get_or_create(group=group, name="Alpha unit")[0]
    a = make_asset(site, asset_class=zeta, asset_ref="A000001")
    b = make_asset(site, asset_class=alpha, asset_ref="A000002")
    data = rows.asset_register(site.pk)
    assert [r["asset_ref"] for r in data.rows] == [b.asset_ref, a.asset_ref]  # (path, ref) would give a, b
