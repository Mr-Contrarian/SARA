"""The data side of a fill (brief 2, 10.17): values come out as SARA holds them."""
from datetime import date

import pytest

from sara.core.models import ClientClassCode, Defect, Field, SeverityLevel, SeverityScale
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
    assert rows.location_path(row) == f"{site.name} / B1"  # no separator fixed in code: default " / "
    assert rows.location_path(row, include_site=False) == "B1"
    assert data.header["site_code"] == site.code and data.header["row_count"] == 1
    assert data.header["work_orders"] == []  # blank when every value is blank (10.17)
    assert data.header["report_date"] == date.today()


def test_defect_without_asset_falls_back_to_its_location():
    contract = make_contract()
    site = make_site(contract)
    loc = make_asset(site).location
    scale = SeverityScale.objects.create(name="S", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    d = Defect.objects.create(location=loc, description="Cracked", severity=level)
    data = rows.defects({"site_id": site.pk})
    assert [r["defect_id"] for r in data.rows] == [d.number]
    r = data.rows[0]
    assert r["asset_ref"] == "" and r["description"] == "Cracked" and r["needs_inspection"] == "No"
    assert rows.location_path(r) == f"{site.name} / B1"


def test_defect_category_is_a_defect_source_and_a_row_value():
    from sara.modules.customer_reports import sources

    contract = make_contract()
    site = make_site(contract)
    loc = make_asset(site).location
    scale = SeverityScale.objects.create(name="S", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    Defect.objects.create(location=loc, description="Cracked", severity=level, category="Safety Related")
    assert ("defect_category", "Defect category") in sources.DEFECT
    assert rows.defects({"site_id": site.pk}).rows[0]["defect_category"] == "Safety Related"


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
            "unit_price": Decimal("10.00"), "total": Decimal("30.00"), "kind": "asset",
            "sor_code": "S-1", "subsystem_name": "CCTV", "rate_description": "Camera service",
            "frequency_months": 6}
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


def _defect(level, status, asset=None, rnd=None, loc=None, text="d"):
    return Defect.objects.create(asset=asset, location=loc, round=rnd, description=text, severity=level,
                                 status=status)


def test_defects_without_a_status_scope_return_open_defects_only():
    contract = make_contract()
    site = make_site(contract)
    loc = make_asset(site).location
    scale = SeverityScale.objects.create(name="S", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    open_d = _defect(level, Defect.Status.OPEN, loc=loc, text="still open")
    _defect(level, Defect.Status.CLOSED, loc=loc, text="done with")
    data = rows.defects({"site_id": site.pk})
    assert [r["defect_id"] for r in data.rows] == [open_d.number]
    assert [r["defect_status"] for r in data.rows] == ["open"]


def test_round_handover_defect_yes_no_counts_only_defects_raised_in_this_round():
    from sara.core.models import Round
    from django.apps import apps
    from sara.modules.rounds import api as rounds_api
    Return, RoundResult = apps.get_model("returns", "Return"), apps.get_model("returns", "RoundResult")
    contract = make_contract()
    site = make_site(contract)
    earlier_asset, this_asset = make_asset(site), make_asset(site)
    scale = SeverityScale.objects.create(name="S", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Minor")
    earlier = Round.objects.create(site=site, contract=contract, period_label="P1", status=Round.Status.CLOSED)
    this = Round.objects.create(site=site, contract=contract, period_label="P2", status=Round.Status.APPROVED)
    _defect(level, Defect.Status.OPEN, asset=earlier_asset, rnd=earlier, text="old")
    _defect(level, Defect.Status.OPEN, asset=this_asset, rnd=this, text="new")
    ret = Return.objects.create(copy_id=rounds_api.create_copy(this.pk, 1), file="returns/x.xlsx")
    for a in (earlier_asset, this_asset):
        RoundResult.objects.create(round=this, asset=a, source_return=ret, result="Pass")
    by_ref = {r["asset_ref"]: r["defect_yes_no"] for r in rows.round_handover(this.pk).rows}
    assert by_ref == {earlier_asset.asset_ref: "No", this_asset.asset_ref: "Yes"}


def _round_with_lines(monkeypatch, lines):
    from sara.core.models import Round
    from sara.modules.billing import api as billing_api
    contract = make_contract()
    site = make_site(contract)
    rnd = Round.objects.create(site=site, contract=contract, period_label="P1")
    monkeypatch.setattr(billing_api, "lines_for_round", lambda round_id: lines)
    return rnd


def _line(**kw):
    from decimal import Decimal
    base = {"contract_number": "C1", "client_wo": "W1", "contractor_wo": "K1", "asset_ref": "A-1",
            "class_name": "Dome", "rate_variant": "", "frequency_code": "6M", "frequency_months": 6,
            "qty": Decimal("1"), "unit_price": Decimal("10.00"), "total": Decimal("10.00"), "kind": "asset",
            "sor_code": "S-1", "subsystem_name": "CCTV", "rate_description": "Dome service"}
    base.update(kw)
    return base


def test_billing_summary_groups_per_asset_lines_and_skips_lump_sums(monkeypatch):
    from decimal import Decimal
    rnd = _round_with_lines(monkeypatch, [
        _line(asset_ref="A-1"), _line(asset_ref="A-2"),
        _line(asset_ref="A-3", sor_code="S-2"),
        _line(asset_ref="A-4", class_name="Box", frequency_months=3, frequency_code="3M"),
        _line(kind="lump_sum", asset_ref="", total=Decimal("99.00")),
    ])
    data = rows.billing_summary(rnd.pk)
    got = [(r["class"], r["frequency"], r["sor_code"], r["count"], r["total"]) for r in data.rows]
    assert got == [("Box", "3M", "S-1", 1, Decimal("10.00")),
                   ("Dome", "6M", "S-1", 2, Decimal("20.00")),
                   ("Dome", "6M", "S-2", 1, Decimal("10.00"))]
    assert data.header["total"] == Decimal("40.00")


def test_billing_summary_ties_sort_by_variant_then_unit_price(monkeypatch):
    from decimal import Decimal
    rnd = _round_with_lines(monkeypatch, [
        _line(asset_ref="A-1", rate_variant="Small", unit_price=Decimal("48.00"), total=Decimal("48.00")),
        _line(asset_ref="A-2", rate_variant="Large", unit_price=Decimal("60.00"), total=Decimal("60.00")),
        _line(asset_ref="A-3", rate_variant="", unit_price=Decimal("70.00"), total=Decimal("70.00")),
        _line(asset_ref="A-4", rate_variant="Large", unit_price=Decimal("55.00"), total=Decimal("55.00")),
    ])
    got = [(r["variant"], r["unit_price"]) for r in rows.billing_summary(rnd.pk).rows]
    # blank first, then by variant name (Large before Small although Small is cheaper), then by price
    assert got == [("", Decimal("70.00")), ("Large", Decimal("55.00")), ("Large", Decimal("60.00")),
                   ("Small", Decimal("48.00"))]


def test_billing_summary_sorts_frequencies_by_months_not_by_code_text(monkeypatch):
    rnd = _round_with_lines(monkeypatch, [
        _line(asset_ref="A-1", frequency_code="12M", frequency_months=12),
        _line(asset_ref="A-2", frequency_code="3M", frequency_months=3),
    ])
    assert [r["frequency"] for r in rows.billing_summary(rnd.pk).rows] == ["3M", "12M"]  # text order is 12M, 3M


def test_location_path_skips_gap_levels_with_their_separator():
    row = {"_loc": ("Site A", ("B1", "Ground", "-", "Cell 4"))}
    assert rows.location_path(row, True, "-", "/", (None, None, " ")) == "Site A-B1/Ground Cell 4"
    assert rows.location_path(row, True, "-", "/", ("", None, None)) == "Site A-B1Ground/Cell 4"
    assert rows.location_path({"_loc": ("Site A", ("", "Floor"))}, False, "-", "/") == "Floor"


def test_location_path_separator_is_the_join_and_defaults_to_slash_with_spaces():
    row = {"_loc": ("Site A", ("B1", "L2", "", "R4"))}
    assert rows.location_path(row) == "Site A / B1 / L2 / R4"
    assert rows.location_path(row, level_sep="") == "Site A / B1 / L2 / R4"  # blank = the default
    assert rows.location_path(row, level_sep=" > ") == "Site A > B1 > L2 > R4"
    assert rows.location_path(row, True, "-", " > ") == "Site A-B1 > L2 > R4"


def test_to_capture_source_is_a_list_of_labels_and_empties_when_captured():
    from sara.modules.customer_reports import sources

    contract = make_contract()
    site = make_site(contract)
    a = make_asset(site)
    ClientClassCode.objects.create(client=site.client, asset_class=a.asset_class, code="CC", serial_required=True)
    Field.objects.filter(role="serial", active=True).update(capture_on_site=True)  # 4a12: only flagged fields list
    assert "to_capture" in {k for k, _, _ in sources.sources_for("asset_register")}
    assert rows.asset_register(site.pk).rows[0]["to_capture"][0] == "Serial"
    a.values = {**(a.values or {}), "serial": "S1"}
    a.save()
    assert "Serial" not in rows.asset_register(site.pk).rows[0]["to_capture"]
