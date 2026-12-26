"""Stage 2b-1 data migration: existing assets keep every value under the shipped field keys."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

OLD = [("core", "0004_auditentry_timestamps"), ("work_order_rules", "0001_initial"), ("returns", "0001_initial")]
NEW = [("core", "0006_user_defined_fields"), ("work_order_rules", "0002_class_group_and_levels"),
       ("returns", "0002_result_values")]


def migrate(targets):
    executor = MigrationExecutor(connection)
    executor.migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    apps = migrate(OLD)
    yield apps
    migrate(NEW)


@pytest.mark.django_db(transaction=True)
def test_columns_become_values_and_rule_fields_rename(old_schema):
    from datetime import date

    a = old_schema
    client = a.get_model("core", "Client").objects.create(name="C", code="MIGC")
    contract = a.get_model("core", "Contract").objects.create(
        client=client, name="K", number="N-1", start_date=date(2026, 1, 1))
    site = a.get_model("core", "Site").objects.create(contract=contract, name="S", code="MIGS")
    loc = a.get_model("core", "Location").objects.create(site=site, building="B1", level="L2", area="Ar")
    sub = a.get_model("core", "Subsystem").objects.create(name="MigSub")
    cls = a.get_model("core", "AssetClass").objects.create(subsystem=sub, name="MigClass")
    maker = a.get_model("core", "Manufacturer").objects.create(name="MigCo")
    full = a.get_model("core", "Asset").objects.create(
        site=site, location=loc, asset_class=cls, description="Cam", manufacturer=maker, model="M1",
        serial="S1", barcode="BC1", asset_ref="A900001")
    bare = a.get_model("core", "Asset").objects.create(
        site=site, location=loc, asset_class=cls, description="", asset_ref="A900002")
    freq = a.get_model("core", "Frequency").objects.create(code="MIG", months=1)
    a.get_model("work_order_rules", "WorkOrderRule").objects.create(
        contract=contract, site=site, subsystem=sub, frequency=freq, valid_from=date(2026, 1, 1),
        scope_buildings=["B1"], scope_level="L2")
    rnd = a.get_model("core", "Round").objects.create(site=site, period_label="P")
    full_pk, bare_pk, sub_pk = full.pk, bare.pk, sub.pk

    new = migrate(NEW)
    Asset = new.get_model("core", "Asset")
    assert Asset.objects.get(pk=full_pk).values == {
        "description": "Cam", "manufacturer": "MigCo", "model": "M1", "serial": "S1", "barcode": "BC1"}
    assert Asset.objects.get(pk=bare_pk).values == {}
    keys = list(new.get_model("core", "Field").objects.order_by("order").values_list("key", flat=True))
    assert keys == ["description", "manufacturer", "model", "serial", "barcode", "condition", "notes"]
    assert list(new.get_model("core", "ValueListItem").objects.filter(
        value_list__key="condition").order_by("order").values_list("value", flat=True)) == ["Good", "Fair", "Poor"]
    assert new.get_model("core", "ClassGroup").objects.get(pk=sub_pk).parent_id is None
    assert new.get_model("core", "AssetClass").objects.get(name="MigClass").group_id == sub_pk
    loc_new = new.get_model("core", "Location").objects.get(site__code="MIGS")
    assert (loc_new.level1, loc_new.level2, loc_new.level3, loc_new.level4) == ("B1", "L2", "Ar", "")
    rule = new.get_model("work_order_rules", "WorkOrderRule").objects.get()
    assert (rule.class_group_id, rule.scope_level1, rule.scope_level2) == (sub_pk, ["B1"], "L2")
    assert rnd.pk


@pytest.fixture(autouse=True)
def _restore_latest_schema():
    yield
    from sara.core.tests.helpers import migrate_latest

    migrate_latest()
