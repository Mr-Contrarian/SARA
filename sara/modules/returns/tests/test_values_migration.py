"""Stage 2b-2 item 7.4: RoundResult.values survive the 2b-1 migrations (condition and notes move into values)."""
from datetime import date

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

OLD = [("rounds", "0003_workbook_format_2"), ("core", "0004_auditentry_timestamps"), ("work_order_rules", "0001_initial"), ("returns", "0001_initial")]
NEW = [("core", "0006_user_defined_fields"), ("work_order_rules", "0002_class_group_and_levels"),
       ("returns", "0002_result_values")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.mark.django_db(transaction=True)
def test_round_result_condition_and_notes_become_values():
    old = migrate(OLD)
    try:
        a = old
        client = a.get_model("core", "Client").objects.create(name="C", code="RVC")
        contract = a.get_model("core", "Contract").objects.create(
            client=client, name="K", number="N-RV", start_date=date(2026, 1, 1))
        site = a.get_model("core", "Site").objects.create(contract=contract, name="S", code="RVS")
        loc = a.get_model("core", "Location").objects.create(site=site, building="B")
        sub = a.get_model("core", "Subsystem").objects.create(name="RVSub")
        cls = a.get_model("core", "AssetClass").objects.create(subsystem=sub, name="RVClass")
        asset = a.get_model("core", "Asset").objects.create(site=site, location=loc, asset_class=cls, asset_ref="A900101")
        asset2 = a.get_model("core", "Asset").objects.create(
            site=site, location=loc, asset_class=cls, asset_ref="A900102")
        freq = a.get_model("core", "Frequency").objects.create(code="RV", months=1)
        rnd = a.get_model("core", "Round").objects.create(site=site, period_label="P")
        tpl_copy = a.get_model("rounds", "WorkbookCopy").objects.create(round=rnd, copy_number=1)
        ret = a.get_model("returns", "Return").objects.create(copy=tpl_copy, file="returns/x.xlsx")
        Result = a.get_model("returns", "RoundResult")
        both = Result.objects.create(round=rnd, asset=asset, source_return=ret, frequency=freq, result="Pass",
                                     condition="Poor", notes="Cracked lens")
        none = Result.objects.create(round=rnd, asset=asset2, source_return=ret, frequency=freq, result="Pass")
        both_pk = both.pk
        none_pk = none.pk
    except Exception:
        migrate(NEW)
        raise
    new = migrate(NEW)
    Result = new.get_model("returns", "RoundResult")
    assert Result.objects.get(pk=both_pk).values == {"condition": "Poor", "notes": "Cracked lens"}
    assert Result.objects.get(pk=none_pk).values == {}


@pytest.fixture(autouse=True)
def _restore_latest_schema():
    yield
    from sara.core.tests.helpers import migrate_latest

    migrate_latest()
