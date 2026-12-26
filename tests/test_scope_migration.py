"""Stage 3b-1 2.3: work_order_rules 0005 turns text scopes into location links and back (spec 5, rule 3)."""
from datetime import date

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from sara.core.tests.helpers import rebuild_database

OLD = [("core", "0009_asset_site_matches_location"), ("work_order_rules", "0004_rule_contract_matches_site")]
NEW = [("work_order_rules", "0005_scope_locations")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    rebuild_database()
    yield migrate(OLD)
    rebuild_database()


@pytest.mark.django_db(transaction=True)
def test_text_scopes_become_links_and_back(old_schema):
    a = old_schema
    client = a.get_model("core", "Client").objects.create(name="C", code="SCM")
    contract = a.get_model("core", "Contract").objects.create(
        client=client, name="K", number="N-1", start_date=date(2026, 1, 1))
    site = a.get_model("core", "Site").objects.create(contract=contract, name="S", code="SCMS")
    group = a.get_model("core", "ClassGroup").objects.create(name="ScmGroup")
    f = a.get_model("core", "Frequency").objects.create(code="SCM", months=1)
    Rule = a.get_model("work_order_rules", "WorkOrderRule")
    common = dict(contract=contract, site=site, class_group=group, frequency=f)
    whole = Rule.objects.create(**common, valid_from=date(2026, 1, 1), valid_to=date(2026, 3, 31))
    two = Rule.objects.create(**common, valid_from=date(2026, 4, 1), valid_to=date(2026, 6, 30),
                              scope_level1=["B", "A"])
    one = Rule.objects.create(**common, valid_from=date(2026, 7, 1), scope_level1=["A"], scope_level2="G")
    ids = (whole.pk, two.pk, one.pk)

    new = migrate(NEW)
    Rule, Location = new.get_model("work_order_rules", "WorkOrderRule"), new.get_model("core", "Location")
    links = {pk: sorted(Rule.objects.get(pk=pk).scope_locations.values_list("level1", "level2", "level3", "level4"))
             for pk in ids}
    assert links == {ids[0]: [], ids[1]: [("A", "", "", ""), ("B", "", "", "")], ids[2]: [("A", "G", "", "")]}
    assert Location.objects.filter(site__code="SCMS").count() == 3

    old = migrate(OLD)
    Rule = old.get_model("work_order_rules", "WorkOrderRule")
    got = {pk: (Rule.objects.get(pk=pk).scope_level1, Rule.objects.get(pk=pk).scope_level2) for pk in ids}
    assert got == {ids[0]: ([], ""), ids[1]: (["A", "B"], ""), ids[2]: (["A"], "G")}
