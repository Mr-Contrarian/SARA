"""A model clean() error on a field the one-field cell form lacks lands on the cell, not a crash."""
import pytest

from sara.core.lists import ModelStore, try_save
from sara.core.models import Field
from sara.core.screens import Column, ListScreen

pytestmark = pytest.mark.django_db

SCREEN = ListScreen(key="test.cell_errors", title="T", help_key="x.y", columns=[Column("type", "Type")],
                    default_columns=["type"], model="core.Field", editable=("type",))


def test_clean_error_for_absent_field_goes_to_the_cell():
    f = Field.objects.create(key="ce-f", label="F", type="text", audience="customer")
    store = ModelStore(SCREEN, Field.objects.all())
    form = store.cell_form(f, "type", {"type": "list"})
    assert not try_save(form, lambda: store.save(form))
    assert "A list field needs a value list." in form.errors["__all__"]
    f.refresh_from_db()
    assert f.type == "text"
