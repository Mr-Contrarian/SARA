"""Declared screens of the class library (stage 4b-1 section 2)."""
from sara.core import screens
from sara.core.screens import TreeScreen

from .impact import class_tree_impact

CLASS_TREE = TreeScreen(
    key="class_library.class_tree", title="Class tree", help_key="class-tree.using-the-tree-screen",
    group_model="core.ClassGroup", parent_field="parent", group_order_field="order",
    leaf_model="core.AssetClass", leaf_parent_field="group",
    group_editable=("name",), leaf_editable=("name", "requires_barcode", "container"),
    leaf_panel_form="sara.modules.class_library.forms.AssetClassPanelForm",
    leaf_label="Class", group_label="Group", impact=class_tree_impact,
)


def register_all():
    for screen in (CLASS_TREE,):
        try:
            screens.get(screen.key)
        except KeyError:
            screens.register(screen)
