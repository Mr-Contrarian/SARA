"""Stage 3b-1 3.1 and 3.2: field audience and the two new ready-made fields."""
import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.urls import reverse

from sara.core.fields import customer_field_keys
from sara.core.models import Field
from sara.core.tests.helpers import make_contract, rebuild_database
from sara.modules.rounds import api as rounds_api
from sara.modules.rounds.models import TemplateField

MESSAGE = "Choose who sees this field: customer or internal."

pytestmark = pytest.mark.django_db


def test_shipped_and_new_fields_are_customer_fields():
    assert set(Field.objects.values_list("audience", flat=True)) == {"customer"}
    new = {f.key: f for f in Field.objects.filter(key__in=["date_installed", "client_asset_id"])}
    assert new["date_installed"].label == "Date installed" and new["date_installed"].type == "date"
    assert new["client_asset_id"].label == "Client asset ID" and new["client_asset_id"].role == "client_asset_id"
    assert new["client_asset_id"].type == "text"
    order = {f.key: f.order for f in Field.objects.all()}
    assert order["condition"] < order["date_installed"] < order["client_asset_id"]


def test_audience_has_no_model_default_and_must_be_chosen():
    field = Field(key="aud", label="Aud", type="text")
    assert field.audience == ""
    with pytest.raises(ValidationError) as exc:
        field.full_clean()
    assert exc.value.message_dict["audience"] == [MESSAGE]
    field.audience = "internal"
    field.full_clean()


def test_customer_field_keys_in_order_and_active_only():
    Field.objects.create(key="inside", label="Inside", audience="internal", order=500)
    Field.objects.create(key="outside", label="Outside", audience="customer", order=501)
    Field.objects.create(key="retired", label="Retired", audience="customer", order=502, active=False)
    keys = customer_field_keys()
    assert "inside" not in keys and "retired" not in keys
    assert keys[-1] == "outside"
    assert keys[:3] == ["description", "manufacturer", "model"]


def test_admin_add_form_has_no_preselected_audience_and_refuses_without_one():
    user = get_user_model().objects.create_superuser("adm", "a@example.invalid", "pw")
    from django.test import Client as HttpClient

    http = HttpClient()
    http.force_login(user)
    page = http.get(reverse("admin:core_field_add"))
    html = page.content.decode()
    select = html[html.index('name="audience"'):]
    select = select[:select.index("</select>")]
    assert "selected" in select and select.count("selected") == 1
    assert '<option value="" selected>' in select  # the blank entry, not a real choice
    resp = http.post(reverse("admin:core_field_add"), {"key": "x1", "label": "X", "type": "text", "audience": "",
                                                       "order": 0, "active": "on"})
    assert resp.status_code == 200 and MESSAGE in resp.content.decode()
    assert not Field.objects.filter(key="x1").exists()


def test_default_template_has_the_new_fields_and_client_asset_id_is_read_only():
    tid = rounds_api.default_template(make_contract().pk)
    rows = {r.key: r for r in TemplateField.objects.filter(template_id=tid)}
    assert rows["client_asset_id"].read_only and not rows["date_installed"].read_only
    keys = list(TemplateField.objects.filter(template_id=tid).order_by("order").values_list("key", flat=True))
    assert keys.index("condition") < keys.index("date_installed") < keys.index("client_asset_id") < keys.index("notes")


OLD = [("core", "0011_alias_tables"), ("rounds", "0004_integrity_protect")]
NEW = [("core", "0013_ready_made_fields"), ("rounds", "0005_templates_gain_new_fields")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    rebuild_database()
    yield migrate(OLD)
    rebuild_database()


@pytest.mark.django_db(transaction=True)
def test_migration_adds_fields_and_template_rows_and_reverses(old_schema):
    a = old_schema
    client = a.get_model("core", "Client").objects.create(name="C", code="FAC")
    contract = a.get_model("core", "Contract").objects.create(client=client, name="K", number="N")
    tpl = a.get_model("rounds", "SheetTemplate").objects.create(contract=contract, name="Old", version=1, active=True)
    TF = a.get_model("rounds", "TemplateField")
    keys = ["level1", "level2", "level3", "level4", "subsystem", "asset_class", "parent_barcode", "description",
            "condition", "notes", "rate_variant", "result", "defect_description", "defect_severity",
            "tech_initials", "date_serviced"]
    for n, key in enumerate(keys, start=1):
        TF.objects.create(template=tpl, key=key, order=n)
    old_fields = {f.key: f.order for f in a.get_model("core", "Field").objects.all()}

    new = migrate(NEW)
    assert set(new.get_model("core", "Field").objects.values_list("audience", flat=True)) == {"customer"}
    got = list(new.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order")
               .values_list("key", flat=True))
    assert got == ["level1", "level2", "level3", "level4", "subsystem", "asset_class", "parent_barcode", "description",
                   "condition", "notes", "date_installed", "client_asset_id", "rate_variant", "result",
                   "defect_description", "defect_severity", "tech_initials", "date_serviced"]
    row = new.get_model("rounds", "TemplateField").objects.get(template_id=tpl.pk, key="client_asset_id")
    assert row.read_only and not row.hidden
    assert list(new.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk)
                .order_by("order").values_list("order", flat=True)) == list(range(1, 19))

    old = migrate(OLD)
    back = list(old.get_model("rounds", "TemplateField").objects.filter(template_id=tpl.pk).order_by("order")
                .values_list("key", flat=True))
    assert back == keys
    assert {f.key: f.order for f in old.get_model("core", "Field").objects.all()} == {
        k: v for k, v in old_fields.items()}


@pytest.mark.parametrize("bad", ["", "public"])
def test_database_refuses_a_field_audience_other_than_customer_or_internal(bad):
    from django.db import IntegrityError, transaction

    with pytest.raises(IntegrityError, match="field_audience_chosen"):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(
                    "INSERT INTO core_field (key, label, type, role, audience, active, \"order\", help_text, "
                    "\"unique\", created_at, updated_at) "
                    "VALUES ('rawbad', 'Raw', 'text', '', %s, true, 0, '', false, now(), now())", [bad])
    with pytest.raises(IntegrityError, match="field_audience_chosen"):
        with transaction.atomic():
            Field.objects.filter(key="description").update(audience=bad)
    with pytest.raises(ValidationError) as exc:
        Field(key="aud2", label="Aud2", type="text", audience="public").full_clean()
    assert "audience" in exc.value.message_dict


def test_demo_fields_are_customer_fields():
    from sara.demo import generator

    generator.generate(1)
    got = dict(Field.objects.filter(key__in=generator.DEMO_FIELD_KEYS).values_list("key", "audience"))
    assert got == {"demo_cable_type": "customer", "demo_battery_date": "customer"}
