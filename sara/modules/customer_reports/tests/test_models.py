import pytest
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction

from sara.core.models import AuditEntry
from sara.modules.customer_reports import sources
from sara.modules.customer_reports.models import CustomerTemplate, TemplateColumn, TemplateHeaderCell

from .helpers import make_template, tiny_workbook

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path / "media"


def test_create_template_is_audited():
    tpl = make_template()
    assert tpl.version == 1 and tpl.first_data_row == 2
    assert AuditEntry.objects.filter(model="customer_reports.CustomerTemplate", object_id=str(tpl.pk), action="create").exists()


def test_name_unique_per_client():
    tpl = make_template(name="One")
    with pytest.raises(ValidationError):
        make_template(client=tpl.client, name="One")
    other = make_template(name="One")  # another client may reuse the name
    assert other.pk != tpl.pk


def test_xlsm_and_non_xlsx_refused():
    tpl = CustomerTemplate(client=make_template().client, name="Bad", kind="defects", sheet_name="")
    tpl.file.save("bad.xlsx", ContentFile(b"not a zip"), save=False)
    with pytest.raises(ValidationError) as exc:
        tpl.save()
    assert exc.value.message_dict["file"] == [
        "Upload the customer's template as an .xlsx file (macro workbooks are not supported)."]


def test_macro_workbook_refused(tmp_path):
    import io
    import zipfile

    data = tiny_workbook()
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name in src.namelist():
            body = src.read(name)
            if name == "[Content_Types].xml":
                body = body.replace(b"sheet.main+xml", b"sheet.macroEnabled.main+xml", 1)
            zf.writestr(name, body)
    with pytest.raises(ValidationError) as exc:
        make_template(data=out.getvalue(), name="Macro")
    assert "macro workbooks" in exc.value.message_dict["file"][0]


def test_sheet_name_must_exist():
    with pytest.raises(ValidationError) as exc:
        make_template(sheet_name="Nope")
    assert exc.value.message_dict["sheet_name"] == ["The file has no sheet 'Nope'."]


def test_first_data_row_at_least_two():
    with pytest.raises(ValidationError) as exc:
        make_template(first_data_row=1)
    assert "first_data_row" in exc.value.message_dict


def test_column_source_must_suit_the_kind():
    tpl = make_template(kind="billing")
    with pytest.raises(ValidationError) as exc:
        TemplateColumn.objects.create(template=tpl, letter="A", source_key="barcode")
    assert exc.value.message_dict["source_key"] == ["'barcode' is not a source of the Billing template kind."]
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="line_total")
    reg = make_template(kind="asset_register")
    with pytest.raises(ValidationError) as exc:
        TemplateColumn.objects.create(template=reg, letter="A", source_key="result")
    assert "not a source of the Asset register template kind" in exc.value.message_dict["source_key"][0]
    with pytest.raises(ValidationError):
        TemplateColumn.objects.create(template=reg, letter="B", source_key="field:no_such_field")
    with pytest.raises(ValidationError):
        TemplateColumn.objects.create(template=reg, letter="C", source_key="work_order:99Z")
    TemplateColumn.objects.create(template=reg, letter="D", source_key="work_order:6M")
    TemplateColumn.objects.create(template=reg, letter="E", source_key="field:description")


def test_source_and_fixed_text_refused_together():
    tpl = make_template()
    with pytest.raises(ValidationError) as exc:
        TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref", fixed_text="x")
    assert exc.value.message_dict["source_key"] == ["Choose a source or fixed text, not both."]
    with pytest.raises(ValidationError) as exc:
        TemplateHeaderCell.objects.create(template=tpl, cell="B4", source_key="site_name", fixed_text="x")
    assert exc.value.message_dict["source_key"] == ["Choose a source or fixed text, not both."]


@pytest.mark.parametrize("letter", ["", "a", "A1", "XFE", "AAAA"])
def test_bad_column_letters(letter):
    tpl = make_template()
    with pytest.raises(ValidationError) as exc:
        TemplateColumn.objects.create(template=tpl, letter=letter)
    assert "letter" in exc.value.message_dict


@pytest.mark.parametrize("cell", ["", "B", "4", "B0", "XFE1", "B1048577", "b4"])
def test_bad_header_cells(cell):
    tpl = make_template()
    with pytest.raises(ValidationError) as exc:
        TemplateHeaderCell.objects.create(template=tpl, cell=cell)
    assert "cell" in exc.value.message_dict


def test_header_source_must_be_a_header_source():
    tpl = make_template()
    with pytest.raises(ValidationError):
        TemplateHeaderCell.objects.create(template=tpl, cell="B4", source_key="asset_ref")
    TemplateHeaderCell.objects.create(template=tpl, cell="B4", source_key="site_name")


def test_column_and_cell_unique_per_template():
    tpl = make_template()
    TemplateColumn.objects.create(template=tpl, letter="A", source_key="asset_ref")
    TemplateHeaderCell.objects.create(template=tpl, cell="B4", fixed_text="x")
    with pytest.raises(ValidationError):
        TemplateColumn.objects.create(template=tpl, letter="A")
    with pytest.raises(ValidationError):
        TemplateHeaderCell.objects.create(template=tpl, cell="B4")
    with pytest.raises(IntegrityError), transaction.atomic():  # the database holds the rule too
        TemplateColumn.objects.bulk_create([TemplateColumn(template=tpl, letter="A")])


def test_value_map_must_be_an_object():
    tpl = make_template()
    with pytest.raises(ValidationError):
        TemplateColumn.objects.create(template=tpl, letter="A", value_map=["a"])


def test_sources_per_kind():
    keys = {k for k, _, _ in sources.sources_for("round_handover")}
    assert {"asset_ref", "result", "serviced_yes_no", "field:description", "work_order:6M"} <= keys
    assert "last_serviced" not in keys and "defect_id" not in keys
    assert "last_serviced" in {k for k, _, _ in sources.sources_for("asset_register")}
    assert {"defect_id", "asset_ref", "severity_label"} <= {k for k, _, _ in sources.sources_for("defects")}
    assert {k for k, _, _ in sources.sources_for("billing")} == {k for k, _ in sources.BILLING_KEYS}
    assert sources.label_of("billing", "line_total") == "Line total"


def test_replacing_the_file_bumps_the_version():
    tpl = make_template()
    tpl.name = "Renamed"
    tpl.save()
    assert tpl.version == 1
    tpl.file.save("new.xlsx", ContentFile(tiny_workbook()), save=False)
    tpl.save()
    tpl.refresh_from_db()
    assert tpl.version == 2


def test_billing_quantity_source_key_is_qty():
    """Brief 10.5: the billing quantity key is `qty`; `quantity` is not a source."""
    tpl = make_template(kind="billing")
    col = TemplateColumn.objects.create(template=tpl, letter="A", source_key="qty")
    assert col.pk and sources.label_of("billing", "qty") == "Quantity"
    with pytest.raises(ValidationError):
        TemplateColumn.objects.create(template=tpl, letter="B", source_key="quantity")
