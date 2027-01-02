"""Default report layouts (4a8 A4): created for each client, with the agreed columns and the audience rules."""
import pytest

from sara.core.models import Client, Field
from sara.core.tests.helpers import make_contract
from sara.modules.customer_reports import api, defaults, kinds
from sara.modules.customer_reports.models import CustomerTemplate

pytestmark = [pytest.mark.django_db, pytest.mark.default_layouts]


def _sources(client, report):
    lay = CustomerTemplate.objects.get(client=client, layout_report=report, is_default=True)
    return [c.source_key for c in lay.columns.order_by("id")], lay


def test_a_new_client_gets_one_default_layout_per_report():
    client = Client.objects.create(name="Fresh", code="FR1")
    made = CustomerTemplate.objects.filter(client=client, is_default=True)
    assert sorted(made.values_list("layout_report", flat=True)) == sorted(r for r, _ in kinds.LAYOUT_REPORTS)
    assert all(not t.file for t in made)
    assert api.ensure_default_layouts(client.pk) == 0  # nothing missing, nothing duplicated


def test_the_default_register_follows_the_brief():
    client = make_contract().client
    keys, lay = _sources(client, kinds.ASSET_REGISTER)
    lead = keys[:10]
    assert lead[0] == "location_path" and lead[1] == "class" and lead[-3:] == ["status", "last_serviced", "work_orders"]
    assert "barcode" in lead and "manufacturer" in lead
    assert not any(k in keys for k in ("client_group_code", "client_class_code", "asset_ref"))
    tags = [i for i, k in enumerate(keys) if "service" in k and "tag" in k]
    assert not tags or tags == [len(keys) - 1]  # service tag last
    for key in keys:
        if key.startswith("field:"):
            assert Field.objects.get(key=key[6:]).audience == "customer"
    assert lay.sort == [{"source": "location_path"}, {"source": "class"}]


def test_the_default_lookup_card_and_other_layouts():
    client = make_contract().client
    keys, _ = _sources(client, kinds.ASSET_LOOKUP)
    assert keys[0] == "class" and keys[-1] == "status"
    assert "barcode" in keys and "manufacturer" in keys
    assert "location_path" not in keys  # the card prints the location itself
    defects, _ = _sources(client, kinds.DEFECTS)
    assert defects[:2] == ["severity_rank", "severity_label"] and "defect_quote" in defects
    summary, lay = _sources(client, kinds.SERVICE_SUMMARY)
    assert summary[0] == "site_code" and lay.group_by == "site_code"
    assurance, _ = _sources(client, kinds.ASSURANCE)
    assert assurance[-1] == "coverage"


def test_every_default_source_is_valid_for_its_kind():
    client = make_contract().client
    for lay in CustomerTemplate.objects.filter(client=client, is_default=True):
        lay.full_clean()  # validates sort, group by and filters
        for col in lay.columns.all():
            col.full_clean()


def test_a_second_run_only_fills_gaps():
    client = make_contract().client
    CustomerTemplate.objects.filter(client=client, layout_report=kinds.DEFECTS).delete()
    assert api.ensure_default_layouts(client.pk) == 1
    assert CustomerTemplate.objects.filter(client=client, is_default=True).count() == len(kinds.LAYOUT_REPORTS)


def test_internal_only_sources_are_hidden_in_the_customer_view():
    assert not api._source_allowed("labour_required", admin=True, customer=True)
    assert api._source_allowed("labour_required", admin=False, customer=False)
    assert not api._source_allowed("asset_ref", admin=False, customer=False)


def test_default_spec_has_no_internal_fields():
    class F:
        def __init__(self, key, role="", audience="customer"):
            self.key, self.label, self.role, self.audience = key, key, role, audience

    spec = defaults.default_spec(kinds.ASSET_REGISTER, [F("descr", "description"), F("secret", audience="internal"),
                                                        F("service_tag"), F("colour")])
    srcs = [c["source_key"] for c in spec["columns"]]
    assert "field:secret" not in srcs and srcs[-1] == "field:service_tag" and "field:colour" in srcs
