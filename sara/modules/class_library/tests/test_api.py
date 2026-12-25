import pytest
from django.core.exceptions import ValidationError

from sara.core.models import AssetClass, Subsystem
from sara.core.tests.helpers import freq
from sara.modules.class_library import api, events
from sara.modules.class_library.models import TaskList

pytestmark = pytest.mark.django_db


@pytest.fixture
def cls():
    return AssetClass.objects.create(subsystem=Subsystem.objects.get(name="Fire"), name="Test panel")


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
