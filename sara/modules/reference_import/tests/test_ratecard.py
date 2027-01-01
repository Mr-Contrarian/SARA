"""Stage 4c section 1: rate card import."""
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile

import sara.modules.pricing.api as pricing
from sara.core.models import AssetClass, ClassGroup, ClientClassCode, Frequency
from sara.core.tests.helpers import make_contract
from sara.modules.reference_import import ratecard as rc
from sara.modules.reference_import.models import RateClassMapping, RateColumnMapping, RateFrequencyMapping
from sara.modules.register_import import api as reader
from sara.modules.register_import.tests.xlsx import workbook

pytestmark = pytest.mark.django_db

HEAD = ["Item", "Frequency", "Kind", "Variant", "Price", "Description", "SOR"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


@pytest.fixture
def world():
    contract = make_contract()
    group = ClassGroup.objects.get(name="CCTV")
    cam = AssetClass.objects.get_or_create(group=group, name="Dome Camera")[0]
    lens = AssetClass.objects.get_or_create(group=group, name="Lens")[0]
    return contract, cam, lens


def mk_user():
    u = get_user_model().objects.create_user("coord")
    u.groups.add(Group.objects.get(name="Coordinator"))
    return u


def parsed_of(rows, head=HEAD, client_id=None):
    sd = reader.read(workbook([head, *rows]), "Register", 1)
    return rc.parse(sd, rc.guess_columns(sd.headings, client_id))


def choices_for(parsed, client_id, extra=None):
    index = rc.class_index(client_id)
    freqs = list(Frequency.objects.all())
    classes = {rc.norm_space(t): rc.guess_class(t, index) for t in parsed.classes}
    classes.update(extra or {})
    return rc.Choices(classes, {rc.norm_space(t): rc.guess_freq(t, freqs) for t in parsed.frequencies})


def test_price_parsing():
    assert rc.parse_price("$1,234.5") == (Decimal("1234.50"), "")
    assert rc.parse_price("10.005")[0] == Decimal("10.01")
    assert rc.parse_price("")[1] == "no price"
    assert "not a number" in rc.parse_price("TBA")[1]
    assert rc.parse_price("-5")[0] is None


def test_kind_blank_follows_frequency_and_unreadable_rows_keep_row_numbers(world):
    contract, cam, lens = world
    parsed = parsed_of([
        ["Dome Camera", "6 Monthly", "", "", "40", "", ""],      # row 2: service
        ["Lens", "", "", "", "120", "Replace lens", ""],          # row 3: remedial
        ["Dome Camera", "6 Monthly", "", "", "abc", "", ""],      # row 4: not a number
        ["Dome Camera", "", "", "", "", "", ""],                  # row 5: no price
        ["Mystery", "", "", "", "5", "", ""],                     # row 6: unknown class
        ["Lens", "Fortnightly", "", "", "5", "", ""],             # row 7: unknown frequency
        ["Lens", "", "service", "", "5", "", ""],                 # row 8: service without frequency
        ["Lens", "6 Monthly", "remedial", "", "5", "", ""],       # row 9: remedial with frequency
        ["Lens", "", "weird", "", "5", "", ""],                   # row 10: bad kind
        ["Lens", "", "", "", "130", "", ""],                      # row 11: repeats row 3
    ])
    p = rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk)
    assert [(ln.number, ln.kind) for ln in p.lines] == [(2, "service"), (3, "remedial")]
    assert [n for n, _ in p.unreadable] == [4, 5, 6, 7, 8, 9, 10, 11]
    reasons = dict(p.unreadable)
    assert "not a number" in reasons[4] and reasons[5] == "no price" and "not mapped" in reasons[6]
    assert "first kept" in reasons[11]
    assert pricing.list_rate_lines(contract.pk) == []  # preview wrote nothing


def test_class_by_name_or_client_code_and_sor_optional(world):
    contract, cam, lens = world
    ClientClassCode.objects.create(client=contract.client, asset_class=lens, code="LNS-9")
    parsed = parsed_of([["dome cameras", "6M", "", "", "40", "", ""], ["LNS-9", "", "", "", "120", "", "SOR-1"]])
    p = rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk)
    assert [(ln.class_id, ln.frequency_code, ln.sor_code) for ln in p.lines] == [(cam.pk, "6M", ""), (lens.pk, "", "SOR-1")]
    counts = rc.apply(p, contract.pk, False)
    assert counts == {"created": 2, "updated": 0, "unchanged": 0, "removed": 0}
    sors = {d["asset_class_id"]: d["sor_code"] for d in pricing.list_rate_lines(contract.pk)}
    assert sors == {cam.pk: "", lens.pk: "SOR-1"}


def test_changed_prices_previewed_old_to_new_and_blank_details_keep_stored(world):
    contract, cam, lens = world
    pricing.set_rate_line(contract_id=contract.pk, kind="remedial", asset_class_id=lens.pk, unit_price=Decimal("100"),
                          description="Keep me", sor_code="S1")
    parsed = parsed_of([["Lens", "", "", "", "120", "", ""]])
    p = rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk)
    assert p.lines[0].status == "changed" and p.lines[0].status_text == "100.00 -> 120.00"
    rc.apply(p, contract.pk, False)
    line = pricing.list_rate_lines(contract.pk)[0]
    assert (line["unit_price"], line["description"], line["sor_code"]) == (Decimal("120.00"), "Keep me", "S1")
    again = rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk)
    assert again.lines[0].status == "unchanged"
    assert rc.apply(again, contract.pk, False)["unchanged"] == 1


def test_replace_existing_counts_and_removes_only_when_ticked(world):
    contract, cam, lens = world
    pricing.set_rate_line(contract_id=contract.pk, kind="remedial", asset_class_id=cam.pk, unit_price=Decimal("9"))
    parsed = parsed_of([["Lens", "", "", "", "120", "", ""]])
    p = rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk)
    assert p.remove_count == 1
    assert rc.apply(p, contract.pk, False)["removed"] == 0 and len(pricing.list_rate_lines(contract.pk)) == 2
    assert rc.apply(p, contract.pk, True)["removed"] == 1
    assert [d["asset_class_id"] for d in pricing.list_rate_lines(contract.pk)] == [lens.pk]


def test_apply_is_audited(world):
    from sara.core.models import AuditEntry
    contract, cam, lens = world
    before = AuditEntry.objects.count()
    parsed = parsed_of([["Lens", "", "", "", "120", "", ""]])
    rc.apply(rc.build_preview(parsed, choices_for(parsed, contract.client_id), contract.pk), contract.pk, False)
    assert AuditEntry.objects.count() > before


def test_mappings_saved_and_reused(world):
    contract, cam, lens = world
    client_id = contract.client_id
    head = ["Item", "Cost"]
    parsed = parsed_of([["Odd Lens", "5"]], head=head)
    assert rc.guess_columns(["Thing", "Cost"], client_id) == {**rc.guess_columns(["Thing", "Cost"]), "unit_price": "Cost"}
    rc.save_columns(client_id, {"asset_class": "Thing", "unit_price": "Cost"})
    assert RateColumnMapping.objects.filter(client_id=client_id).count() == len(rc.TARGETS)
    cols = rc.guess_columns(["Thing", "Cost"], client_id)
    assert cols["asset_class"] == "Thing" and cols["unit_price"] == "Cost"
    assert rc.saved_class(client_id, "Odd Lens") == (False, None)
    rc.save_choices(client_id, parsed, rc.Choices({"odd lens": lens.pk}, {}))
    assert rc.saved_class(client_id, "odd  LENS") == (True, lens.pk)
    rc.save_choices(client_id, parsed, rc.Choices({"odd lens": None}, {}))
    assert rc.saved_class(client_id, "Odd Lens") == (True, None) and RateClassMapping.objects.count() == 1
    assert rc.saved_frequency(client_id, "x") == (False, None)
    RateFrequencyMapping.objects.create(client_id=client_id, source_text="Yearly", frequency=Frequency.objects.get(months=12))
    assert rc.saved_frequency(client_id, "yearly")[0]


def test_screen_end_to_end_resolves_unknown_class_once(client, world):
    contract, cam, lens = world
    client.force_login(mk_user())
    data = workbook([HEAD, ["Dome Camera", "6 Monthly", "", "", "40", "", ""], ["Odd Lens", "", "", "", "120", "", ""],
                     ["Lens", "", "", "", "abc", "", ""]])
    resp = client.post("/reference-import/rate-card/", {"contract": contract.pk,
                                                       "file": SimpleUploadedFile("rc.xlsx", data)})
    assert resp.status_code == 302
    url = resp["Location"]
    assert "Unit price" in client.get(url).content.decode()
    post = {"columns_posted": "1", "contract": contract.pk, "sheet": "Register", "heading_row": "1",
            "col_asset_class": "Item", "col_frequency": "Frequency", "col_kind": "Kind", "col_variant": "Variant",
            "col_unit_price": "Price", "col_description": "Description", "col_sor_code": "SOR"}
    page = client.post(url, {**post, "action": "resolve"}).content.decode()
    assert "Odd Lens" in page and "Leave out" in page
    post.update(resolve_posted="1", cls_0=cam.pk, cls_1=lens.pk, cls_2=lens.pk, freq_0=Frequency.objects.get(code="6M").pk)
    page = client.post(url, {**post, "action": "preview"}).content.decode()
    assert "2 new, 0 changed" in page and "not a number" in page and "Row 4" in page
    resp = client.post(url, {**post, "action": "apply"})
    assert resp.status_code == 302
    assert len(pricing.list_rate_lines(contract.pk)) == 2
    assert "2 new line" in client.get(resp["Location"]).content.decode()
    # next time the unknown class is remembered: pre-picked in the resolve step
    resp = client.post("/reference-import/rate-card/", {"contract": contract.pk, "file": SimpleUploadedFile("rc.xlsx", data)})
    page = client.post(resp["Location"], {"columns_posted": "1", "contract": contract.pk, "sheet": "Register",
                                         "heading_row": "1", "col_asset_class": "Item", "col_unit_price": "Price",
                                         "action": "resolve"}).content.decode()
    assert f'<option value="{lens.pk}" selected>' in page


def test_screen_needs_permission_and_required_columns(client, world):
    contract, _c, _l = world
    assert client.get("/reference-import/rate-card/").status_code in (302, 403)
    client.force_login(mk_user())
    data = workbook([HEAD, ["Lens", "", "", "", "1", "", ""]])
    url = client.post("/reference-import/rate-card/", {"contract": contract.pk,
                                                      "file": SimpleUploadedFile("rc.xlsx", data)})["Location"]
    page = client.post(url, {"columns_posted": "1", "contract": contract.pk, "sheet": "Register", "heading_row": "1",
                             "action": "resolve"}).content.decode()
    assert rc.NEEDS in page
