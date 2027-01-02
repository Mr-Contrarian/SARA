"""Stores of the class library's managed lists (core/lists.py documents the store methods)."""
from sara.core.lists import ModelStore


def _path_labels(form):
    if "applies_to_groups" in form.fields:
        form.fields["applies_to_groups"].label_from_instance = lambda g: g.path()
        form.fields["applies_to_groups"].required = False
    return form


class FieldStore(ModelStore):
    """Fields: the group restriction is chosen by group path; the model's own checks (list needs a value
    list, the site asset ref rules) refuse a bad edit with their message on the cell."""

    def cell_form(self, obj, key, data=None):
        return _path_labels(super().cell_form(obj, key, data))

    def add_form(self, data=None):
        return _path_labels(super().add_form(data))
