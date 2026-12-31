"""Stage 4a4 brief 9.5: undoing an import keeps a location a work order rule's scope uses.

Lives outside the register_import module because it needs the work_order_rules api and that module may import
core only (.importlinter, contract `Register import imports core only`)."""
from datetime import date

import pytest

from sara.core.models import Asset, Location
from sara.core.tests.helpers import contract_for, freq
from sara.modules.register_import import importer
from sara.modules.register_import.tests.test_import import media, row, stage, world  # noqa: F401 (fixtures)
from sara.modules.work_order_rules import api as rules_api

pytestmark = pytest.mark.django_db


def test_undo_keeps_a_location_the_run_created_when_a_rule_scope_uses_it(world):  # noqa: F811
    run = importer.run_import(stage(world, [row(b="B2"), row(b="B3")]))
    scoped = Location.objects.get(site=world["site"], level1="B2")
    assert scoped.pk in run.created_location_ids
    rules_api.upsert_rule(
        contract_id=contract_for(world["site"]).pk, site_id=world["site"].pk, class_group_id=world["root"].pk,
        frequency_id=freq("6M").pk, valid_from=date(2026, 1, 1), scope_location_ids=[scoped.pk])
    importer.undo_import(run)
    assert not Asset.objects.exists()
    assert [loc.level1 for loc in Location.objects.filter(site=world["site"])] == ["B2"]  # B3 went, B2 stayed
