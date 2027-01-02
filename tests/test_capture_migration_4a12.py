"""Stage 4a12 A4/A5: layouts lose the To capture column; fields flagged before stay flagged `for every class`."""
import importlib

import pytest

from sara.core.models import CAPTURE_EVERY, Field, Site
from sara.core.tests.helpers import make_contract, make_site
from sara.modules.rounds.models import SheetTemplate, TemplateField

pytestmark = pytest.mark.django_db

lose = importlib.import_module("sara.modules.rounds.migrations.0009_templates_lose_to_capture_column")


def test_existing_layouts_lose_the_to_capture_column_and_nothing_else():
    from django.apps import apps

    tpl = SheetTemplate.objects.create(contract=make_contract(), name="Mig layout")
    for i, key in enumerate(["level1", "to_capture", "open_defects"], start=1):
        TemplateField.objects.bulk_create([TemplateField(template=tpl, key=key, label="", order=i)])  # skips clean()
    lose.forwards(apps, None)
    assert list(TemplateField.objects.filter(template=tpl).order_by("order").values_list("key", flat=True)) == [
        "level1", "open_defects"]


def test_new_settings_default_so_nothing_is_flagged_by_the_migration():
    """A5: the migration adds the rule as `every` and nothing else; a flagged field stays flagged as before."""
    assert Field._meta.get_field("capture_rule").default == CAPTURE_EVERY
    assert Field.objects.filter(capture_on_site=True).count() == Field.objects.filter(
        capture_on_site=True, capture_rule=CAPTURE_EVERY).count()
    assert make_site(make_contract()).capture_blank_levels is False and Site._meta.get_field(
        "capture_blank_levels").default is False
