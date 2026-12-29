from sara.core.tests.helpers import contract_for  # noqa: E402
import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, ClassGroup
from sara.core.tests.helpers import freq
from sara.modules.class_library import api, events
from sara.modules.class_library.models import TaskList

pytestmark = pytest.mark.django_db


@pytest.fixture
def cls():
    return AssetClass.objects.create(group=ClassGroup.objects.get(name="Fire"), name="Test panel")


def test_set_get_and_replace(cls):
    f = freq("6M")
    assert api.get_task_list(cls.pk, f.pk) is None
    first = api.set_task_list(cls.pk, f.pk, ["a", "b"])
    assert api.get_task_list(cls.pk, f.pk) == ["a", "b"]
    assert api.set_task_list(cls.pk, f.pk, ["b", "a", "c"]) == first
    assert api.get_task_list(cls.pk, f.pk) == ["b", "a", "c"]
    assert TaskList.objects.count() == 1


def test_one_list_per_pair_and_order_preserved(cls):
    api.set_task_list(cls.pk, freq("12M").pk, ["z", "y"])
    api.set_task_list(cls.pk, freq("6M").pk, ["x"])
    rows = api.list_task_lists([cls.pk])
    assert [r["frequency_id"] for r in rows] == [freq("6M").pk, freq("12M").pk]
    assert rows[1]["tasks"] == ["z", "y"]


@pytest.mark.parametrize("bad", [[""], ["ok", "  "], "text", [1]])
def test_bad_tasks_refused(cls, bad):
    with pytest.raises(ValidationError):
        api.set_task_list(cls.pk, freq("6M").pk, bad)


def test_events_published_on_save_and_delete(cls):
    seen = []

    def receiver(sender, **kw):
        seen.append((kw["deleted"], kw["asset_class_id"]))

    events.task_list_changed.connect(receiver, dispatch_uid="t")
    try:
        api.set_task_list(cls.pk, freq("6M").pk, ["a"])
        TaskList.objects.get().delete()
    finally:
        events.task_list_changed.disconnect(dispatch_uid="t")
    assert seen == [(False, cls.pk), (True, cls.pk)]


def test_bad_list_is_never_stored(cls):
    with pytest.raises(ValidationError):
        api.set_task_list(cls.pk, freq("6M").pk, [""])
    assert TaskList.objects.count() == 0


# -- Stage 3b-1 3.4: task lists per site ---------------------------------------------------------

@pytest.fixture
def site():
    from sara.core.tests.helpers import make_site
    return make_site()


def test_fallback_order_site_then_preset_then_none(cls, site):
    f = freq("6M")
    assert api.get_task_list(cls.pk, f.pk, site_id=site.pk) is None
    api.set_task_list(cls.pk, f.pk, ["preset"])
    assert api.get_task_list(cls.pk, f.pk, site_id=site.pk) == ["preset"]
    api.set_task_list(cls.pk, f.pk, ["mine"], site_id=site.pk)
    assert api.get_task_list(cls.pk, f.pk, site_id=site.pk) == ["mine"]
    assert api.get_task_list(cls.pk, f.pk) == ["preset"]  # no site: the preset


def test_set_task_list_replaces_within_its_own_scope(cls, site):
    f = freq("6M")
    preset = api.set_task_list(cls.pk, f.pk, ["p"])
    own = api.set_task_list(cls.pk, f.pk, ["s"], site_id=site.pk)
    assert own != preset
    assert api.set_task_list(cls.pk, f.pk, ["s2"], site_id=site.pk) == own
    assert TaskList.objects.count() == 2
    assert api.get_task_list(cls.pk, f.pk) == ["p"]


def test_copy_presets_to_site_sets_source_and_never_overwrites(cls, site):
    api.set_task_list(cls.pk, freq("6M").pk, ["a"])
    api.set_task_list(cls.pk, freq("12M").pk, ["b"])
    api.set_task_list(cls.pk, freq("12M").pk, ["edited"], site_id=site.pk)
    assert api.copy_presets_to_site(site.pk) == 1
    copied = TaskList.objects.get(site=site, frequency=freq("6M"))
    assert copied.source_preset.site_id is None and copied.tasks == ["a"]
    assert api.get_task_list(cls.pk, freq("12M").pk, site_id=site.pk) == ["edited"]
    assert api.copy_presets_to_site(site.pk) == 0  # second run changes nothing


def test_copy_is_independent_of_the_preset(cls, site):
    api.set_task_list(cls.pk, freq("6M").pk, ["a"])
    api.copy_presets_to_site(site.pk)
    api.set_task_list(cls.pk, freq("6M").pk, ["a", "new"])
    assert api.get_task_list(cls.pk, freq("6M").pk, site_id=site.pk) == ["a"]


def test_list_task_lists_site_wins_and_reports_source(cls, site):
    api.set_task_list(cls.pk, freq("6M").pk, ["p6"])
    api.set_task_list(cls.pk, freq("12M").pk, ["p12"])
    api.set_task_list(cls.pk, freq("12M").pk, ["s12"], site_id=site.pk)
    rows = {r["frequency_id"]: r for r in api.list_task_lists([cls.pk], site_id=site.pk)}
    assert rows[freq("6M").pk]["source"] == "preset" and rows[freq("6M").pk]["tasks"] == ["p6"]
    assert rows[freq("12M").pk]["source"] == "site" and rows[freq("12M").pk]["tasks"] == ["s12"]
    assert len(rows) == 2
    only_presets = api.list_task_lists([cls.pk])
    assert {r["source"] for r in only_presets} == {"preset"}
    assert [r["tasks"] for r in only_presets] == [["p6"], ["p12"]]


def test_other_sites_lists_never_leak(cls, site):
    from sara.core.tests.helpers import make_site
    other = make_site(contract_for(site))
    api.set_task_list(cls.pk, freq("6M").pk, ["other"], site_id=other.pk)
    assert api.list_task_lists([cls.pk], site_id=site.pk) == []
    assert api.get_task_list(cls.pk, freq("6M").pk, site_id=site.pk) is None


def test_uniqueness_constraints(cls, site):
    from django.db import IntegrityError, transaction
    f = freq("6M")
    TaskList.objects.create(asset_class=cls, frequency=f, tasks=["a"])
    TaskList.objects.create(asset_class=cls, frequency=f, site=site, tasks=["a"])
    for kwargs in ({}, {"site": site}):
        with pytest.raises(IntegrityError), transaction.atomic():
            TaskList.objects.create(asset_class=cls, frequency=f, tasks=["a"], **kwargs)


def test_site_protected_and_preset_delete_nulls_source(cls, site):
    from django.db.models import ProtectedError
    api.set_task_list(cls.pk, freq("6M").pk, ["a"])
    api.copy_presets_to_site(site.pk)
    with pytest.raises(ProtectedError):
        site.delete()
    TaskList.objects.get(site__isnull=True).delete()
    assert TaskList.objects.get(site=site).source_preset is None


def test_delete_site_task_lists_leaves_presets(cls, site):
    api.set_task_list(cls.pk, freq("6M").pk, ["a"])
    api.copy_presets_to_site(site.pk)
    assert api.delete_site_task_lists(site.pk) == 1
    assert TaskList.objects.filter(site__isnull=True).count() == 1


def test_event_carries_site_id(cls, site):
    seen = []

    def receiver(sender, **kw):
        seen.append(kw["site_id"])

    events.task_list_changed.connect(receiver, dispatch_uid="s")
    try:
        api.set_task_list(cls.pk, freq("6M").pk, ["a"])
        api.set_task_list(cls.pk, freq("6M").pk, ["a"], site_id=site.pk)
    finally:
        events.task_list_changed.disconnect(dispatch_uid="s")
    assert seen == [None, site.pk]
