"""Stage 3b-1 2.5: alias tables (spec 5, integrity rule 5)."""
import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse

from sara.core.models import AssetClass, AssetClassAlias, ClassGroup, Manufacturer, ManufacturerAlias
from sara.core.tests.helpers import rebuild_database
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = pytest.mark.django_db


def make_class(name):
    return AssetClass.objects.create(group=ClassGroup.objects.first(), name=name)


def test_alias_unique_case_insensitive_and_trimmed():
    a, b = make_class("Alias A"), make_class("Alias B")
    AssetClassAlias.objects.create(asset_class=a, alias="  Smoke Det ")
    assert AssetClassAlias.objects.get().alias == "Smoke Det"
    with pytest.raises(ValidationError, match="'smoke det' is already a name or alias of Alias A."):
        AssetClassAlias.objects.create(asset_class=b, alias="smoke det")
    # the database constraint holds even when save() validation is bypassed
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            AssetClassAlias.objects.bulk_create([AssetClassAlias(asset_class=b, alias="SMOKE DET")])
    m = Manufacturer.objects.create(name="Maker A")
    ManufacturerAlias.objects.create(manufacturer=m, alias="MA Ltd")
    with pytest.raises(ValidationError, match="already a name or alias of Maker A"):
        ManufacturerAlias.objects.create(manufacturer=Manufacturer.objects.create(name="Maker B"), alias=" ma ltd")


def test_alias_may_not_equal_a_name():
    a, b = make_class("Alias A"), make_class("Alias B")
    with pytest.raises(ValidationError, match="'alias a' is already a name or alias of Alias A."):
        AssetClassAlias.objects.create(asset_class=b, alias="alias a")
    m = Manufacturer.objects.create(name="Maker A")
    with pytest.raises(ValidationError, match="'MAKER A' is already a name or alias of Maker A."):
        ManufacturerAlias.objects.create(manufacturer=Manufacturer.objects.create(name="Maker B"), alias="MAKER A")
    with pytest.raises(ValidationError):
        AssetClassAlias.objects.create(asset_class=a, alias="   ")
    assert m.alias_list == []


def test_alias_editing_and_admin_inlines():
    user = get_user_model().objects.create_superuser("adm", "a@example.invalid", "pw")
    from django.test import Client as HttpClient

    http = HttpClient()
    http.force_login(user)
    a = make_class("Alias A")
    AssetClassAlias.objects.create(asset_class=a, alias="One")
    row = AssetClassAlias.objects.get()
    row.alias = "One"
    row.save()  # re-saving itself is not a clash
    for name, pk in (("assetclass", a.pk), ("manufacturer", Manufacturer.objects.create(name="M").pk)):
        resp = http.get(reverse(f"admin:core_{name}_change", args=[pk]))
        assert resp.status_code == 200 and "aliases-TOTAL_FORMS" in resp.content.decode()


OLD = [("core", "0010_defect_one_site")]
NEW = [("core", "0011_alias_tables")]


def migrate(targets):
    MigrationExecutor(connection).migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


@pytest.fixture
def old_schema():
    rebuild_database()
    yield migrate(OLD)
    rebuild_database()


def _seed(apps, class_aliases, maker_aliases):
    Group = apps.get_model("core", "ClassGroup")
    group = Group.objects.first()
    for name, aliases in class_aliases.items():
        apps.get_model("core", "AssetClass").objects.create(group=group, name=name, aliases=aliases)
    for name, aliases in maker_aliases.items():
        apps.get_model("core", "Manufacturer").objects.create(name=name, aliases=aliases)


@pytest.mark.django_db(transaction=True)
def test_alias_migration_copies_lists_and_back(old_schema):
    _seed(old_schema, {"Mig One": ["zeta", " M-One ", "alpha"], "Mig Two": []}, {"Mig Maker": ["MM Ltd"]})
    new = migrate(NEW)
    rows = sorted(new.get_model("core", "AssetClassAlias").objects.values_list("asset_class__name", "alias"))
    assert rows == [("Mig One", "M-One"), ("Mig One", "alpha"), ("Mig One", "zeta")]
    assert list(new.get_model("core", "ManufacturerAlias").objects.values_list("manufacturer__name", "alias")) == [
        ("Mig Maker", "MM Ltd")]
    old = migrate(OLD)
    cls = old.get_model("core", "AssetClass")
    assert cls.objects.get(name="Mig One").aliases == ["zeta", "M-One", "alpha"]  # original list order, not alphabetical
    assert cls.objects.get(name="Mig Two").aliases == []
    assert old.get_model("core", "Manufacturer").objects.get(name="Mig Maker").aliases == ["MM Ltd"]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("class_aliases,maker_aliases,owners", [
    ({"Clash A": ["Shared"], "Clash B": ["shared "]}, {}, ("Clash A", "Clash B")),
    ({"Clash A": [], "Clash B": ["clash a"]}, {}, ("Clash A", "Clash B")),
    ({}, {"Maker A": ["X Ltd"], "Maker B": ["x ltd"]}, ("Maker A", "Maker B")),
])
def test_alias_migration_stops_on_a_clash_naming_both_owners(old_schema, class_aliases, maker_aliases, owners):
    _seed(old_schema, class_aliases, maker_aliases)
    with pytest.raises(RuntimeError) as exc:
        migrate(NEW)
    assert all(o in str(exc.value) for o in owners) and "is already a name or alias of" in str(exc.value)


def _raw_insert(table, fk_col, owner_pk, alias):
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute(
            f"INSERT INTO {table} ({fk_col}, alias, created_at, updated_at) VALUES (%s, %s, now(), now())",
            [owner_pk, alias],
        )


@pytest.mark.parametrize("pad", [" grader eye ", "GRADER EYE", "  Grader Eye"])
def test_database_refuses_alias_differing_only_by_case_or_edge_spaces(pad):
    a, b = make_class("Alias A"), make_class("Alias B")
    AssetClassAlias.objects.create(asset_class=a, alias="Grader Eye")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            _raw_insert("core_assetclassalias", "asset_class_id", b.pk, pad)
    m1, m2 = Manufacturer.objects.create(name="Maker A"), Manufacturer.objects.create(name="Maker B")
    ManufacturerAlias.objects.create(manufacturer=m1, alias="Grader Eye")
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            _raw_insert("core_manufactureralias", "manufacturer_id", m2.pk, pad)


@pytest.mark.parametrize("alias", ["alias a", "  ALIAS A ", "Alias A"])
def test_database_refuses_class_alias_equal_to_a_class_name(alias):
    make_class("Alias A")
    b = make_class("Alias B")
    with pytest.raises(IntegrityError) as exc:
        with transaction.atomic():
            _raw_insert("core_assetclassalias", "asset_class_id", b.pk, alias)
    assert f"'{alias.strip()}' is already a name or alias of Alias A." in str(exc.value)
    # an update to a clashing name is refused too
    ok = AssetClassAlias.objects.create(asset_class=b, alias="fine")
    with pytest.raises(IntegrityError, match="is already a name or alias of Alias A."):
        with transaction.atomic():
            AssetClassAlias.objects.filter(pk=ok.pk).update(alias=alias)


@pytest.mark.parametrize("alias", ["maker a", "  MAKER A ", "Maker A"])
def test_database_refuses_manufacturer_alias_equal_to_a_manufacturer_name(alias):
    Manufacturer.objects.create(name="Maker A")
    b = Manufacturer.objects.create(name="Maker B")
    with pytest.raises(IntegrityError) as exc:
        with transaction.atomic():
            _raw_insert("core_manufactureralias", "manufacturer_id", b.pk, alias)
    assert f"'{alias.strip()}' is already a name or alias of Maker A." in str(exc.value)
    ok = ManufacturerAlias.objects.create(manufacturer=b, alias="fine")
    with pytest.raises(IntegrityError, match="is already a name or alias of Maker A."):
        with transaction.atomic():
            ManufacturerAlias.objects.filter(pk=ok.pk).update(alias=alias)
    # a class alias may equal a manufacturer name: the rule is per table
    c = make_class("Alias C")
    AssetClassAlias.objects.create(asset_class=c, alias="Maker A")
