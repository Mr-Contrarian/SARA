"""Brief 4a4 section 10 / clarification 11.1: core/0023 turns the Condition list into the 1 to 5 scale."""
import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

OLD = [("core", "0022_severity_preset_ranks")]
NEW = [("core", "0023_condition_scale")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture(autouse=True)
def _restore_latest_schema():
    yield
    from sara.core.tests.helpers import migrate_latest

    migrate_latest()


def _make_asset(apps, condition):
    Client = apps.get_model("core", "Client")
    client = Client.objects.create(name="CS", code="CSC")
    site = apps.get_model("core", "Site").objects.create(client=client, name="S", code="CSS")
    loc = apps.get_model("core", "Location").objects.create(site=site, level1="B1")
    group = apps.get_model("core", "ClassGroup").objects.filter(name="CCTV").first()
    cls = apps.get_model("core", "AssetClass").objects.create(group=group, name="CSClass")
    apps.get_model("core", "Asset").objects.create(
        site=site, location=loc, asset_class=cls, asset_ref="A990001", values={"condition": condition})


def _items(apps):
    Item = apps.get_model("core", "ValueListItem")
    rows = Item.objects.filter(value_list__key="condition").order_by("order", "id")
    return [(i.value, i.retired_at is not None) for i in rows]


@pytest.mark.django_db(transaction=True)
def test_unused_items_are_deleted_and_the_five_created():
    apps = migrate(OLD)
    ValueList = apps.get_model("core", "ValueList")
    apps.get_model("core", "ValueListItem").objects.create(
        value_list=ValueList.objects.get(key="condition"), value="Mine", order=9)
    other = ValueList.objects.create(key="other", name="Other", group_id=ValueList.objects.get(key="condition").group_id)
    apps.get_model("core", "ValueListItem").objects.create(value_list=other, value="Good", order=0)
    _make_asset(apps, "2")
    new = migrate(NEW)
    assert _items(new) == [("1", False), ("2", False), ("3", False), ("4", False), ("5", False), ("Mine", False)]
    assert list(new.get_model("core", "ValueListItem").objects.filter(
        value_list__key="other").values_list("value", flat=True)) == ["Good"]
    field = new.get_model("core", "Field").objects.get(key="condition")
    assert field.label == "Condition (1-5)"
    assert field.help_text == "1 Very good, 2 Good, 3 Fair, 4 Poor, 5 Very poor (1 is best)."
    assert field.key == "condition"


@pytest.mark.django_db(transaction=True)
def test_items_held_by_an_asset_are_retired_not_deleted():
    apps = migrate(OLD)
    _make_asset(apps, "Fair")
    new = migrate(NEW)
    got = _items(new)
    assert ("Good", True) in got and ("Fair", True) in got and ("Poor", True) in got
    assert [v for v, retired in got if not retired] == ["1", "2", "3", "4", "5"]
    Asset = new.get_model("core", "Asset")
    assert Asset.objects.get(asset_ref="A990001").values == {"condition": "Fair"}  # no value rewritten
