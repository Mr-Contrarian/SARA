"""Stage 3b-1 3.4: class_library 0002/0003 make every list a preset, copy it to each site, and reverse."""
from datetime import date

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from sara.core.tests.helpers import rebuild_database

OLD = [("class_library", "0001_initial"), ("core", "0014_client_class_code")]
NEW = [("class_library", "0003_copy_presets_to_sites")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    rebuild_database()
    yield migrate(OLD)
    rebuild_database()


@pytest.mark.django_db(transaction=True)
def test_lists_become_presets_then_site_copies_and_back(old_schema):
    a = old_schema
    client = a.get_model("core", "Client").objects.create(name="C", code="TLM")
    contract = a.get_model("core", "Contract").objects.create(
        client=client, name="K", number="N-TL", start_date=date(2026, 1, 1))
    Site = a.get_model("core", "Site")
    s1 = Site.objects.create(contract=contract, name="S1", code="TLM1")
    s2 = Site.objects.create(contract=contract, name="S2", code="TLM2")
    group = a.get_model("core", "ClassGroup").objects.create(name="TlmGroup")
    cls = a.get_model("core", "AssetClass").objects.create(group=group, name="TlmClass")
    f6 = a.get_model("core", "Frequency").objects.create(code="TL6", months=6)
    f12 = a.get_model("core", "Frequency").objects.create(code="TL12", months=12)
    TL = a.get_model("class_library", "TaskList")
    TL.objects.create(asset_class=cls, frequency=f6, tasks=["x", "y"])
    TL.objects.create(asset_class=cls, frequency=f12, tasks=["z"])

    new = migrate(NEW)
    TL = new.get_model("class_library", "TaskList")
    presets = TL.objects.filter(site__isnull=True)
    assert sorted(t.tasks for t in presets) == [["x", "y"], ["z"]]
    for site_id in (s1.pk, s2.pk):
        copies = TL.objects.filter(site_id=site_id)
        assert sorted(t.tasks for t in copies) == [["x", "y"], ["z"]]
        assert all(c.source_preset_id and c.source_preset.site_id is None for c in copies)

    old = migrate(OLD)
    TL = old.get_model("class_library", "TaskList")
    assert sorted(t.tasks for t in TL.objects.all()) == [["x", "y"], ["z"]]  # nothing lost, presets only
