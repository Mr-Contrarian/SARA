"""Report layouts (4a8 A1 to A3): a layout is a customer template with no workbook, sharing the column model."""
import pytest
from django.core.exceptions import ValidationError

from sara.core.models import Field
from sara.core.tests.helpers import make_contract
from sara.modules.customer_reports import api, kinds, sources
from sara.modules.customer_reports.errors import FillRefused
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn

from .helpers import make_template

pytestmark = pytest.mark.django_db


def make_layout(client, report="asset_register", name="Asset Register", default=True, **kw):
    return CustomerTemplate.objects.create(
        client=client, name=name, kind=kinds.LAYOUT_KIND[report], layout_report=report, is_default=default, **kw)


def add(tpl, letter, source="", heading="", **kw):
    return TemplateColumn.objects.create(template=tpl, letter=letter, source_key=source, heading=heading, **kw)


def test_a_layout_needs_no_workbook_and_an_upload_still_does():
    client = make_contract().client
    assert make_layout(client).pk
    with pytest.raises(ValidationError) as err:
        CustomerTemplate.objects.create(client=client, name="Upload", kind="asset_register")
    assert "file" in err.value.message_dict


def test_a_layout_cannot_hold_a_workbook_or_a_wrong_kind():
    client = make_contract().client
    with pytest.raises(ValidationError) as err:
        CustomerTemplate.objects.create(client=client, name="Bad", kind="defects", layout_report="asset_register")
    assert "kind" in err.value.message_dict
    with pytest.raises(ValidationError):
        CustomerTemplate.objects.create(client=client, name="Bad2", kind="asset_register", layout_report="nonsense")


def test_the_lookup_card_layout_uses_the_asset_register_sources():
    client = make_contract().client
    card = make_layout(client, "asset_lookup", "Asset lookup")
    assert card.kind == kinds.ASSET_REGISTER
    add(card, "A", "barcode")
    with pytest.raises(ValidationError):
        add(card, "B", "no_such_source")


def test_assurance_is_a_layout_only_kind_with_its_own_sources():
    client = make_contract().client
    lay = make_layout(client, "assurance", "Assurance")
    add(lay, "A", "subsystem")
    add(lay, "B", "coverage")
    assert sources.is_source("assurance", "due")
    assert not sources.is_source("assurance", "asset_ref")
    with pytest.raises(ValidationError):
        CustomerTemplate.objects.create(client=client, name="U", kind="assurance")


def test_sort_group_and_filters_are_checked_against_the_report():
    client = make_contract().client
    lay = make_layout(client, sort=[{"source": "class", "desc": False}], group_by="status", offered_filters=["site", "q"])
    lay.save()
    for bad in ({"sort": [{"source": "class"}] * 4}, {"sort": [{"source": "nope"}]}, {"group_by": "nope"},
                {"offered_filters": ["contract"]}):
        lay2 = CustomerTemplate.objects.get(pk=lay.pk)
        for k, v in bad.items():
            setattr(lay2, k, v)
        with pytest.raises(ValidationError):
            lay2.save()


def test_a_value_list_field_can_be_offered_as_a_filter(field_factory=None):
    client = make_contract().client
    Field.objects.create(key="zone", label="Zone", audience="customer")
    lay = make_layout(client, offered_filters=["field:zone"])
    assert lay.offered_filters == ["field:zone"]


def test_one_default_per_client_and_report_but_any_number_of_copies():
    client = make_contract().client
    make_layout(client)
    with pytest.raises(Exception):
        make_layout(client, name="Second default")
    make_layout(client, name="Copy 1", default=False)
    make_layout(client, name="Copy 2", default=False)
    make_layout(client, "defects", "Defects")  # another report is fine


def test_layouts_stay_out_of_the_upload_template_screens(client, django_user_model):
    c = make_contract().client
    make_layout(c)
    make_template(c, name="Upload")
    assert CustomerTemplate.objects.filter(layout_report="").count() == 1
    assert [t.name for t in api.layouts_for(c.pk)] == ["Asset Register"]


def test_a_layout_cannot_be_filled():
    client = make_contract().client
    lay = make_layout(client)
    with pytest.raises(FillRefused):
        api.fill(lay.pk, {"site_id": 1})


def test_save_as_new_copies_columns_and_settings_and_is_not_the_default():
    client = make_contract().client
    lay = make_layout(client, sort=[{"source": "class", "desc": True}], group_by="status", offered_filters=["site"])
    add(lay, "A", "class", "Type")
    add(lay, "B", "", "Note", fixed_text="x")
    copy = api.save_as_new(lay.pk, " Night report ")
    assert (copy.name, copy.is_default, copy.layout_report) == ("Night report", False, "asset_register")
    assert (copy.sort, copy.group_by, copy.offered_filters) == (lay.sort, "status", ["site"])
    assert [(c.letter, c.heading) for c in copy.columns.all()] == [("A", "Type"), ("B", "Note")]
    assert lay.columns.count() == 2
    assert api.get_layout(client.pk, "asset_register").pk == lay.pk
    assert api.get_layout(client.pk, "asset_register", copy.pk).pk == copy.pk
    assert [t.name for t in api.layouts_for(client.pk, "asset_register")] == ["Asset Register", "Night report"]


def test_save_as_new_refuses_a_blank_or_taken_name():
    client = make_contract().client
    lay = make_layout(client)
    with pytest.raises(FillRefused):
        api.save_as_new(lay.pk, " ")
    with pytest.raises(FillRefused):
        api.save_as_new(lay.pk, "Asset Register")


def test_another_clients_layout_is_not_returned_for_a_copy_id():
    a, b = make_contract().client, make_contract().client
    make_layout(a)
    other = make_layout(b)
    assert api.get_layout(a.pk, "asset_register", other.pk) is None


def test_internal_asset_ref_is_admin_only_and_internal_fields_hide_in_the_customer_view():
    client = make_contract().client
    Field.objects.create(key="cost_code", label="Cost code", audience="internal")
    Field.objects.create(key="zone", label="Zone", audience="customer")
    lay = make_layout(client)
    add(lay, "A", "asset_ref")
    add(lay, "B", "field:cost_code")
    add(lay, "C", "field:zone", "Area")
    add(lay, "D", "class")
    keys = lambda **kw: [c["key"] for c in api.layout_columns(lay, **kw)]  # noqa: E731
    assert keys(admin=True) == ["asset_ref", "field:cost_code", "field:zone", "class"]
    assert keys() == ["field:cost_code", "field:zone", "class"]
    assert keys(customer=True) == ["field:zone", "class"]
    assert [h["heading"] for h in api.layout_columns(lay, customer=True)] == ["Area", "Class"]
    assert "asset_ref" not in [s[0] for s in api.layout_sources("asset_register")]
    assert "asset_ref" in [s[0] for s in api.layout_sources("asset_register", admin=True)]
    assert "field:cost_code" not in [s[0] for s in api.layout_sources("asset_register", customer=True)]
