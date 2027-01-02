"""Declared screens of the class library (stage 4b-1 sections 2.1 to 2.4, 2.8)."""
from django.urls import reverse
from django.utils.html import format_html

from sara.core import screens
from sara.core.screens import Column, ListScreen, TreeScreen

from .impact import class_tree_impact

CLASS_TREE = TreeScreen(
    key="class_library.class_tree", title="Class tree", help_key="class-tree.using-the-tree-screen",
    group_model="core.ClassGroup", parent_field="parent", group_order_field="order",
    leaf_model="core.AssetClass", leaf_parent_field="group",
    group_editable=("name",), leaf_editable=("name", "requires_barcode", "container"),
    leaf_panel_form="sara.modules.class_library.forms.AssetClassPanelForm",
    leaf_label="Class", group_label="Group", impact=class_tree_impact,
)


def _groups_text(obj):
    return ", ".join(g.path() for g in obj.applies_to_groups.all()) or "All"


FIELDS = ListScreen(
    key="class_library.fields", title="Fields", help_key="fields-and-value-lists.using-the-fields-screen",
    columns=[Column("label", "Label"), Column("key", "Key"), Column("type", "Type"), Column("value_list", "Value list"),
             Column("applies_to_groups", "Only on subsystem or group"), Column("audience", "Seen by"),
             Column("capture_on_site", "Capture on site when blank"), Column("capture_rule", "Capture rule"),
             Column("active", "Active")],
    default_columns=["label", "key", "type", "value_list", "applies_to_groups", "audience", "active"],
    model="core.Field",
    editable=("label", "type", "value_list", "applies_to_groups", "audience", "capture_on_site", "capture_rule", "active"),
    can_add=True, add_fields=("key", "label", "type", "value_list", "applies_to_groups", "audience"),
    order_field="order", can_delete=True, display={"applies_to_groups": _groups_text},
)

VALUE_LISTS = ListScreen(
    key="class_library.value_lists", title="Value lists",
    help_key="fields-and-value-lists.using-the-value-lists-screen",
    columns=[Column("name", "Name"), Column("group", "Group"), Column("key", "Key"), Column("items", "Items"),
             Column("active", "Active")],
    default_columns=["name", "group", "key", "items", "active"],
    model="core.ValueList", editable=("name", "group"), can_add=True, add_fields=("group", "key", "name"),
    retire_field="active", can_delete=True,
    display={"items": lambda o: format_html(
        '<a href="{}">{} item(s)</a>', reverse("class_library:value_list_items", args=[o.pk]), o.n_items)},
)

VALUE_LIST_GROUPS = ListScreen(
    key="class_library.value_list_groups", title="Value list groups",
    help_key="fields-and-value-lists.using-the-value-lists-screen",
    columns=[Column("name", "Name"), Column("lists", "Lists")], default_columns=["name", "lists"],
    model="core.ValueListGroup", editable=("name",), can_add=True, order_field="order", can_delete=True,
    display={"lists": lambda o: str(o.n_lists)},
)

VALUE_LIST_ITEMS = ListScreen(
    key="class_library.value_list_items", title="Value list items",
    help_key="fields-and-value-lists.using-the-value-lists-screen",
    columns=[Column("value", "Value"), Column("status", "Status")], default_columns=["value", "status"],
    model="core.ValueListItem", editable=("value",), can_add=True, add_fields=("value",), order_field="order",
    retire_field="retired_at",
    display={"status": lambda o: "Retired" if o.retired_at else "In use"},
)

FREQUENCIES = ListScreen(
    key="class_library.frequencies", title="Frequencies", help_key="class-library.using-the-frequencies-screen",
    columns=[Column("code", "Code"), Column("months", "Months", numeric=True)], default_columns=["code", "months"],
    model="core.Frequency", editable=("code", "months"), can_add=True, can_delete=True,
)


def register_all():
    for screen in (CLASS_TREE, FIELDS, VALUE_LISTS, VALUE_LIST_GROUPS, VALUE_LIST_ITEMS, FREQUENCIES):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
