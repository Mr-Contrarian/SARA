"""Stage 4c section 3: property tests over the labour rate rules (spec 8b) and a golden demo quote."""
import json
import pathlib
import re
from decimal import ROUND_HALF_UP, Decimal

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

import sara.modules.pricing.api as pricing
from sara.modules.pricing.models import ContractLabourRate, LabourClass, LabourRole, WorkType
from sara.modules.quotes import builder, outputs
from tests.test_quote_builder import D, defect, rate, world

pytestmark = pytest.mark.django_db
GOLDEN = pathlib.Path(__file__).parent / "golden" / "quote_demo.json"
money = st.decimals(min_value="0.01", max_value="500", places=2)
mult = st.decimals(min_value="0.5", max_value="3", places=2)
cents = lambda x: x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)  # noqa: E731


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(default=money, m=mult, exact=st.one_of(st.none(), money), band=st.one_of(st.none(), money),
       exact_is_override=st.booleans(), minimum=st.decimals(min_value="0", max_value="4", places=2),
       hours=st.decimals(min_value="0.25", max_value="12", places=2))
def test_labour_rule_order_and_minimum_charge(default, m, exact, band, exact_is_override, minimum, hours):
    contract, _site, _level = world()
    cls = LabourClass.objects.get_or_create(name="Prop")[0]
    role = LabourRole.objects.create(labour_class=cls, name=f"P{LabourRole.objects.count()}", default_rate=default,
                                     min_charge_hours=minimum)
    wt = WorkType.objects.create(name=f"W{WorkType.objects.count()}", multiplier=m)
    if exact is not None:
        kw = {"rate_override": exact} if exact_is_override else {"explicit_rate": exact}
        ContractLabourRate.objects.create(contract=contract, role=role, work_type=wt, **kw)
    if band is not None:
        ContractLabourRate.objects.create(contract=contract, role=role, work_type=None, explicit_rate=band)
    got = pricing.labour_rate(contract_id=contract.pk, role_id=role.pk, work_type_id=wt.pk)
    if exact is not None:
        want, number = cents(exact * (m if exact_is_override else 1)), 1
    elif band is not None:
        want, number = cents(band * m), 2
    else:
        want, number = cents(default * m), 3
    assert (got["rate"], got["rule_number"]) == (want, number)
    billed = max(hours, minimum)
    assert cents(got["rate"] * billed) >= cents(got["rate"] * hours)  # the minimum never lowers a charge


@settings(max_examples=60, deadline=None)
@given(subtotal=st.decimals(min_value="0", max_value="100000", places=2), setting=st.sampled_from(["exclusive", "inclusive", "none"]))
def test_totals_add_up(subtotal, setting):
    t = builder.totals_for(subtotal, setting)
    assert t.ex_gst + t.gst == t.total
    assert t.total == (cents(subtotal * D("1.1")) if setting == "exclusive" else subtotal)


def demo_quote():
    contract, site, level = world(markup="10")
    d = defect(site, level, description="Lens cracked")
    q = builder.create_quote(contract, site, [d.pk])
    rl = rate(contract, "150.00")
    builder.add_line(q, "remedial", defect_id=d.pk, qty="2", rate_line_id=rl.pk)
    cls = LabourClass.objects.get_or_create(name="Tech")[0]
    role = LabourRole.objects.create(labour_class=cls, name=f"Demo tech {LabourRole.objects.count()}", default_rate=D("80"), min_charge_hours=D("1"))
    after = WorkType.objects.get(name="After hours")  # shipped, multiplier 1.5
    builder.add_line(q, "labour", defect_id=d.pk, role_id=role.pk, work_type_id=after.pk, hours="0.5")
    builder.add_line(q, "part", defect_id=d.pk, description="Lens", qty="3", cost="40.00")
    builder.update_header(q, client_ref="PO-1", notes="")
    return q


def test_golden_demo_quote(update_golden):
    """Hand check: remedial 150.00 x 2 = 300.00. Labour 80 x 1.5 = 120.00 an hour, 0.5 h billed as the 1 h minimum = 120.00.
    Part 40.00 + 10% = 44.00 x 3 = 132.00. Subtotal 552.00, GST (added) 55.20, total 607.20."""
    q = demo_quote()
    t = builder.quote_totals(q)
    data = {"lines": [{"kind": ln.kind, "description": ln.description, "qty": str(ln.qty), "hours": str(ln.billed_hours),
                       "unit_price": str(ln.unit_price), "total": str(ln.line_total), "rule": ln.rate_rule}
                      for ln in q.lines.order_by("pk")],
            "subtotal": str(t.subtotal), "gst": str(t.gst), "total": str(t.total)}
    text = json.dumps(data, indent=1, sort_keys=True) + "\n"
    if update_golden:
        GOLDEN.write_text(text)
    assert GOLDEN.exists(), "golden file missing: run pytest --update-golden and tell Caleb"
    assert text == GOLDEN.read_text()
    assert (data["subtotal"], data["gst"], data["total"]) == ("552.00", "55.20", "607.20")


def test_pdf_parses_with_number_and_total():
    q = demo_quote()
    builder.issue(q)
    raw = outputs.pdf(q)
    assert len(re.findall(rb"/Type /Page\b", raw)) >= 1
    body = raw.decode("latin-1")
    assert q.number in body and "607.20" in body and "552.00" in body and "Lens cracked" in body
    many = demo_quote()
    for i in range(80):  # long quotes break across pages
        builder.add_line(many, "part", description=f"Item {i}", qty="1", cost="1")
    assert len(re.findall(rb"/Type /Page\b", outputs.pdf(many))) >= 2
