"""Stage 4a8 A7: field order is one distinct sequence; the migration renumbers ties in today's shown order."""
import importlib

import pytest
from django.apps import apps

from sara.core.models import Field

pytestmark = pytest.mark.django_db
migration = importlib.import_module("sara.core.migrations.0031_field_order_distinct")


def shown():
    return list(Field.objects.order_by("order", "key").values_list("key", flat=True))


def test_tied_orders_are_renumbered_keeping_the_shown_order():
    Field.objects.update(order=0)  # every field tied, shown by key
    before = shown()
    migration.renumber(apps, None)
    assert shown() == before
    orders = list(Field.objects.values_list("order", flat=True))
    assert sorted(orders) == list(range(1, len(orders) + 1))


def test_partial_ties_keep_their_place():
    keys = shown()
    a, b, c = keys[0], keys[1], keys[2]
    Field.objects.filter(key=a).update(order=5)
    Field.objects.filter(key=b).update(order=5)
    Field.objects.filter(key=c).update(order=2)
    before = shown()
    migration.renumber(apps, None)
    assert shown() == before
    assert len(set(Field.objects.values_list("order", flat=True))) == Field.objects.count()


def test_a_new_field_goes_last_in_the_sequence():
    migration.renumber(apps, None)
    top = max(Field.objects.values_list("order", flat=True))
    f = Field(key="zz_new", label="New", audience="customer", order=top + 1)
    f.full_clean()
    f.save()
    assert shown()[-1] == "zz_new"
