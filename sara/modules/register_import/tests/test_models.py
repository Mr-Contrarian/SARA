"""Stage 4a4 section 1: the import records and core.create_asset."""
import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from sara.core.assets import create_asset
from sara.core.models import Asset, AssetClass, AuditEntry, ClassGroup, Field, Location
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.register_import.models import ImportAlias, ImportColumn, ImportMapping, ImportRun

pytestmark = pytest.mark.django_db


@pytest.fixture
def client():
    return make_contract().client


def test_mapping_name_is_unique_per_client(client):
    ImportMapping.objects.create(client=client, name="Sheet A", heading_row=3)
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportMapping.objects.create(client=client, name="Sheet A", heading_row=1)
    other = make_contract().client
    ImportMapping.objects.create(client=other, name="Sheet A")


def test_column_heading_unique_and_trimmed(client):
    m = ImportMapping.objects.create(client=client, name="m")
    c = ImportColumn.objects.create(mapping=m, heading="  Building ", target="level1")
    assert c.heading == "Building"
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportColumn.objects.create(mapping=m, heading="Building", target="ignore")


def test_single_target_at_most_once_but_fields_and_ignore_repeat(client):
    m = ImportMapping.objects.create(client=client, name="m")
    ImportColumn.objects.create(mapping=m, heading="A", target="level1")
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportColumn.objects.create(mapping=m, heading="B", target="level1")
    ImportColumn.objects.create(mapping=m, heading="C", target="ignore")
    ImportColumn.objects.create(mapping=m, heading="D", target="ignore")
    ImportColumn.objects.create(mapping=m, heading="E", target="field:model")
    ImportColumn.objects.create(mapping=m, heading="F", target="field:serial")


def test_column_target_is_checked(client):
    m = ImportMapping.objects.create(client=client, name="m")
    with pytest.raises(ValidationError):
        ImportColumn(mapping=m, heading="A", target="level9").full_clean()
    ImportColumn(mapping=m, heading="A", target="rate_variant").full_clean()


def test_mapping_usable_needs_level1_and_class(client):
    m = ImportMapping.objects.create(client=client, name="m")
    assert not m.is_usable()
    ImportColumn.objects.create(mapping=m, heading="A", target="level1")
    assert not m.is_usable()
    ImportColumn.objects.create(mapping=m, heading="B", target="class")
    assert m.is_usable()


def test_alias_unique_case_insensitive(client):
    m = ImportMapping.objects.create(client=client, name="m")
    ImportAlias.objects.create(mapping=m, field_key="condition", source_text=" Six ", target="5")
    with pytest.raises(IntegrityError), transaction.atomic():
        ImportAlias.objects.create(mapping=m, field_key="condition", source_text="six", target="4")
    ImportAlias.objects.create(mapping=m, field_key="other", source_text="six", target="x")


def test_mapping_delete_is_blocked_by_a_run(client):
    site = make_site(client=client)
    m = ImportMapping.objects.create(client=client, name="m")
    run = ImportRun.objects.create(mapping=m, site=site, file_name="a.xlsx", sheet_name="S")
    assert run.status == "staged"
    with pytest.raises(Exception):
        m.delete()


def test_import_records_are_audited(client):
    m = ImportMapping.objects.create(client=client, name="m")
    assert AuditEntry.objects.filter(model="register_import.ImportMapping", object_id=str(m.pk)).exists()


def _class():
    return AssetClass.objects.get_or_create(group=ClassGroup.objects.get(name="CCTV"), name="Test camera")[0]


def test_create_asset_sets_ref_and_cleans_values():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    desc = Field.objects.get(role="description")
    asset = create_asset(site.pk, loc.pk, _class().pk, {desc.key: "  Dome  "}, user=None)
    assert asset.asset_ref.startswith("A") and asset.status == "active"
    assert asset.values[desc.key] == "Dome"
    assert AuditEntry.objects.filter(model="core.Asset", object_id=str(asset.pk), action="create").exists()


def test_create_asset_refuses_bad_values_and_writes_nothing():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    before = Asset.objects.count()
    with pytest.raises(ValidationError):
        create_asset(site.pk, loc.pk, _class().pk, {"condition": "not on the list"}, user=None)
    assert Asset.objects.count() == before


def test_create_asset_refuses_location_of_another_site():
    site, other = make_site(), make_site()
    loc = Location.objects.create(site=other, level1="B1")
    with pytest.raises(ValidationError):
        create_asset(site.pk, loc.pk, _class().pk, {}, user=None)


def test_create_asset_container_needs_a_barcode():
    site = make_site()
    loc = Location.objects.create(site=site, level1="B1")
    cls = AssetClass.objects.create(group=ClassGroup.objects.get(name="CCTV"), name="Rack X", container=True)
    with pytest.raises(ValidationError):
        create_asset(site.pk, loc.pk, cls.pk, {}, user=None)
