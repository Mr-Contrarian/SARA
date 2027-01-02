"""Quote Builder: pricing, totals, numbering, status changes, screens and outputs (stage 4c section 2)."""
import datetime
import io
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import Client as WebClient

import sara.modules.pricing.api as pricing
from sara.core.models import AssetClass, ClassGroup, Defect, Frequency, Round, SeverityLevel, SeverityScale
from sara.core.tests.helpers import make_asset, make_contract, make_site
from sara.modules.pricing.models import ContractLabourRate, LabourClass, LabourRole, RateLine, WorkType
from sara.modules.quotes import api, builder, outputs
from sara.modules.quotes.models import Quote, QuoteCounter, QuoteDefect, QuoteLine

pytestmark = pytest.mark.django_db
D = Decimal


def world(gst="exclusive", markup="10", require_ref=False):
    contract = make_contract()
    contract.gst_setting, contract.parts_markup_pct, contract.require_client_ref = gst, D(markup), require_ref
    contract.save()
    site = make_site(contract)
    scale = SeverityScale.objects.create(name=f"S{contract.pk}", contract=contract)
    level = SeverityLevel.objects.create(scale=scale, rank=1, name="Urgent")
    return contract, site, level


def defect(site, level, **kw):
    asset = kw.pop("asset", None) or make_asset(site)
    return Defect.objects.create(asset=asset, severity=level, description=kw.pop("description", "Cracked lens"), **kw)


def rate(contract, price="100.00", variant="", name="Test camera"):
    cls = AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name=name)[0]
    return RateLine.objects.create(contract=contract, kind="remedial", asset_class=cls, variant=variant,
                                   unit_price=D(price), description="Replace lens")


def role(default="80", minimum="1"):
    cls = LabourClass.objects.get_or_create(name="Tech")[0]
    return LabourRole.objects.create(labour_class=cls, name=f"R{LabourRole.objects.count()}",
                                     default_rate=D(default), min_charge_hours=D(minimum))


def wt(name, mult="1"):
    return WorkType.objects.get_or_create(name=name, defaults={"multiplier": D(mult)})[0]


# ---- labour rate rules (8b) ----

def test_labour_rate_three_rules():
    contract, site, level = world()
    r, night = role("80"), wt("Night", "1.5")
    assert pricing.labour_rate(contract_id=contract.pk, role_id=r.pk, work_type_id=night.pk)["rule_number"] == 3
    assert pricing.labour_rate(contract_id=contract.pk, role_id=r.pk, work_type_id=night.pk)["rate"] == D("120.00")
    ContractLabourRate.objects.create(contract=contract, role=r, work_type=None, explicit_rate=D("90"))
    got = pricing.labour_rate(contract_id=contract.pk, role_id=r.pk, work_type_id=night.pk)
    assert (got["rule_number"], got["rate"]) == (2, D("135.00"))
    ContractLabourRate.objects.create(contract=contract, role=r, work_type=night, explicit_rate=D("200"))
    got = pricing.labour_rate(contract_id=contract.pk, role_id=r.pk, work_type_id=night.pk)
    assert (got["rule_number"], got["rate"]) == (1, D("200.00"))


# ---- pricing lines ----

def test_remedial_labour_and_part_lines():
    contract, site, level = world(markup="10")
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    rl = rate(contract, "100.00")
    ln = builder.add_line(q, "remedial", defect_id=d.pk, qty="3", rate_line_id=rl.pk)
    assert (ln.unit_price, ln.line_total) == (D("100.00"), D("300.00"))
    r = role("80", "2")
    ln = builder.add_line(q, "labour", defect_id=d.pk, role_id=r.pk, work_type_id=wt("Normal").pk, hours="1")
    assert (ln.billed_hours, ln.line_total) == (D("2.00"), D("160.00"))  # minimum charge applies
    assert "default rate" in ln.rate_rule
    ln = builder.add_line(q, "part", description="Lens", qty="2", cost="10.05")
    assert (ln.unit_price, ln.line_total) == (D("11.06"), D("22.11"))  # 10.05*1.1 = 11.055 -> 11.06 ; 22.11 total
    assert builder.quote_totals(q).subtotal == D("482.11")


def test_bad_lines_refused():
    contract, site, level = world()
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    other = rate(make_contract())
    for kwargs in (dict(kind="remedial", qty="1", rate_line_id=other.pk), dict(kind="remedial", qty="0", rate_line_id=1),
                   dict(kind="part", description="", cost="1"), dict(kind="part", description="x", cost="-1"),
                   dict(kind="labour", hours="0"), dict(kind="nope")):
        with pytest.raises(ValidationError):
            builder.add_line(q, **kwargs)
    with pytest.raises(ValidationError):  # a defect that is not on the quote
        builder.add_line(q, "part", defect_id=defect(site, level).pk, description="x", cost="1")


def test_saved_price_does_not_move_until_reprice():
    contract, site, level = world()
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    rl = rate(contract, "100.00")
    builder.add_line(q, "remedial", defect_id=d.pk, qty="1", rate_line_id=rl.pk)
    rl.unit_price = D("120.00")
    rl.save()
    assert q.lines.get().line_total == D("100.00")
    changes = builder.reprice(q)
    assert [(o, n) for _l, o, n in changes] == [(D("100.00"), D("120.00"))]
    assert q.lines.get().line_total == D("120.00")


@pytest.mark.parametrize("setting,gst,total,ex", [("exclusive", "10.00", "110.00", "100.00"),
                                                  ("inclusive", "9.09", "100.00", "90.91"),
                                                  ("none", "0.00", "100.00", "100.00")])
def test_gst_settings(setting, gst, total, ex):
    t = builder.totals_for(D("100"), setting)
    assert (t.gst, t.total, t.ex_gst) == (D(gst), D(total), D(ex))


# ---- defects on a quote ----

def test_addable_rules():
    contract, site, level = world()
    a, b, inspect = defect(site, level), defect(site, level), defect(site, level, needs_inspection=True)
    other_site = make_site(contract)
    elsewhere = defect(other_site, level)
    q = builder.create_quote(contract, site, [a.pk])
    for bad in (inspect, elsewhere):
        with pytest.raises(ValidationError):
            builder.add_defects(q, [bad.pk])
    q2 = Quote.objects.create(contract=contract, site=site, number="X")
    with pytest.raises(ValidationError, match="Already on quote"):
        builder.add_defects(q2, [a.pk])
    with pytest.raises(ValidationError):  # all or nothing
        builder.add_defects(q2, [b.pk, a.pk])
    assert not q2.quote_defects.exists()
    addable, inspecting = builder.available_defects(contract, site)
    assert [d.pk for d, why in addable if not why] == [b.pk]
    assert [d.pk for d in inspecting] == [inspect.pk]


def test_round_of_another_contract_not_offered():
    contract, site, level = world()
    other = make_contract()
    other.client = contract.client
    other.save()
    rnd = Round.objects.create(site=site, contract=other, period_label="P1")
    mine = defect(site, level)
    theirs = defect(site, level, round=rnd)
    addable, _ = builder.available_defects(contract, site)
    assert [d.pk for d, _w in addable] == [mine.pk]
    assert theirs.pk not in [d.pk for d, _w in addable]


# ---- numbering ----

def test_numbers_never_reused():
    contract, site, level = world()
    first = builder.create_quote(contract, site, [])
    second = builder.create_quote(contract, site, [])
    first.delete()
    third = builder.create_quote(contract, site, [])
    assert [first.number, second.number, third.number] == ["Q-0001", "Q-0002", "Q-0003"]
    assert QuoteCounter.objects.get().last == 3


# ---- status ----

def full_quote(**kw):
    contract, site, level = world(**kw)
    d = defect(site, level)
    q = builder.create_quote(contract, site, [d.pk])
    builder.add_line(q, "part", defect_id=d.pk, description="Lens", qty="1", cost="50")
    return q, d


def test_issue_approve_moves_defects_and_locks():
    q, d = full_quote()
    builder.issue(q, datetime.date(2027, 1, 10))
    q.refresh_from_db(); d.refresh_from_db()
    assert (q.status, d.status, q.valid_until) == ("issued", "quoted", datetime.date(2027, 2, 9))
    with pytest.raises(ValidationError, match="Only a draft"):
        builder.add_line(q, "part", description="x", cost="1")
    builder.approve(q)
    d.refresh_from_db()
    assert (q.status, d.status) == ("approved", "approved")
    with pytest.raises(ValidationError):
        builder.reject(q)


def test_reject_and_expiry_reopen_defects():
    q, d = full_quote()
    builder.issue(q, datetime.date(2027, 1, 10))
    builder.reject(q)
    d.refresh_from_db()
    assert d.status == "open" and api.defect_quotes([d.pk]) == {}
    builder.add_defects(Quote.objects.create(contract=q.contract, site=q.site, number="Z"), [d.pk])  # free again
    q2, d2 = full_quote()
    builder.issue(q2, datetime.date(2027, 1, 1))
    assert builder.expire_due(datetime.date(2027, 1, 31)) == 0
    assert builder.expire_due(datetime.date(2027, 2, 1)) == 1
    d2.refresh_from_db(); q2.refresh_from_db()
    assert (q2.status, d2.status) == ("expired", "open")
    with pytest.raises(ValidationError, match="expired"):
        builder.approve(q2)


def test_issue_refusals():
    q, d = full_quote(require_ref=True)
    with pytest.raises(ValidationError, match="reference"):
        builder.issue(q)
    builder.update_header(q, client_ref="PO-1", notes="n")
    builder.issue(q)
    empty = builder.create_quote(q.contract, q.site, [])
    builder.update_header(empty, client_ref="PO-2", notes="")
    with pytest.raises(ValidationError, match="at least one line"):
        builder.issue(empty)


def test_expire_command():
    q, d = full_quote()
    builder.issue(q, datetime.date(2020, 1, 1))
    out = io.StringIO()
    call_command("expire_quotes", stdout=out)
    assert "Expired 1" in out.getvalue()


def test_quote_and_defect_changes_are_audited():
    from sara.core.models import AuditEntry
    q, d = full_quote()
    builder.issue(q)
    builder.approve(q)
    quote_rows = AuditEntry.objects.filter(model__iendswith="quote", object_id=str(q.pk))
    assert quote_rows.filter(action="update").count() >= 2
    assert AuditEntry.objects.filter(model__iendswith="defect", object_id=str(d.pk), action="update").count() >= 2


# ---- defect report ----

def test_defect_report_shows_quote():
    from sara.modules.reports import data
    q, d = full_quote()
    builder.issue(q)
    report = data.defects(q.site_id, status="quoted")
    section = report["sections"][0]
    cols = section["columns"]
    row = section["rows"][0]
    assert row[cols.index("Quote")] == q.number and row[cols.index("Quote status")] == "Issued"


# ---- screens ----

def login(perms_group):
    user = get_user_model().objects.create_user(f"u{perms_group}", password="x")
    user.groups.add(Group.objects.get(name=perms_group))
    c = WebClient()
    c.force_login(user)
    return c


def test_screens_end_to_end():
    contract, site, level = world()
    d = defect(site, level)
    rl = rate(contract, "100.00")
    c = login("Coordinator")
    assert c.get("/quotes/").status_code == 200
    page = c.get(f"/quotes/new/?contract={contract.pk}&site={site.pk}").content.decode()
    assert "Cracked lens" in page
    resp = c.post("/quotes/new/", {"contract": contract.pk, "site": site.pk, "defect": [d.pk], "create": "1"})
    q = Quote.objects.get()
    assert resp.status_code == 302 and resp["Location"] == f"/quotes/{q.pk}/"
    assert c.post(f"/quotes/{q.pk}/", {"_action": "add_line", "kind": "remedial", "defect": d.pk, "qty": "2",
                                       "rate_line": rl.pk}).status_code == 302
    page = c.get(f"/quotes/{q.pk}/").content.decode()
    assert "200.00" in page and "Totals" in page
    c.post(f"/quotes/{q.pk}/", {"_action": "issue"})
    q.refresh_from_db()
    assert q.status == "issued"
    assert "Q-0001" in c.get("/quotes/").content.decode()
    c.post(f"/quotes/{q.pk}/", {"_action": "approve"})
    q.refresh_from_db()
    assert q.status == "approved"


def test_record_refuses_edit_without_permission():
    q, d = full_quote()
    viewer = get_user_model().objects.create_user("v", password="x")
    from django.contrib.auth.models import Permission
    viewer.user_permissions.add(Permission.objects.get(codename="view_quote"))
    c = WebClient()
    c.force_login(viewer)
    assert c.get(f"/quotes/{q.pk}/").status_code == 200
    assert c.post(f"/quotes/{q.pk}/", {"_action": "issue"}).status_code == 403
    assert c.get(f"/quotes/{q.pk}/pdf/").status_code == 404  # a draft is not a customer copy


# ---- outputs ----

def test_pdf_and_xlsx_show_only_customer_content():
    from openpyxl import load_workbook
    q, d = full_quote()
    d.material_required, d.labour_required, d.plant_required = "SECRET-MATERIAL", "SECRET-LABOUR", "SECRET-PLANT"
    d.save()
    builder.update_header(q, client_ref="PO-77", notes="INTERNAL-NOTE")
    builder.issue(q)
    data = outputs.pdf(q)
    assert data.startswith(b"%PDF")
    wb = load_workbook(io.BytesIO(outputs.xlsx(q)))
    text = " ".join(str(c.value) for row in wb.active.iter_rows() for c in row if c.value is not None)
    for wanted in (q.number, "PO-77", "Lens", "Cracked lens", "Total"):
        assert wanted in text
    for hidden in ("SECRET-MATERIAL", "SECRET-LABOUR", "SECRET-PLANT", "INTERNAL-NOTE", "markup", "cost"):
        assert hidden not in text
    assert b"SECRET" not in data and b"INTERNAL" not in data
    c = login("Coordinator")
    assert c.get(f"/quotes/{q.pk}/pdf/")["Content-Type"] == "application/pdf"
    assert c.get(f"/quotes/{q.pk}/xlsx/").status_code == 200
