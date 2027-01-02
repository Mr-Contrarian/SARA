"""URL conf for the list component tests: managed lists over value list groups (they have an order field)."""
from django import forms
from django.urls import include, path

from sara.core import lists, screens
from sara.core.models import ValueListGroup

GROUPS = screens.ListScreen(
    key="t.groups", title="Groups", help_key="getting-around.lists-and-columns",
    columns=[screens.Column("name", "Name"), screens.Column("order", "Order", numeric=True)],
    default_columns=["name"],
    model="core.ValueListGroup", editable=("name",), can_add=True, order_field="order", can_delete=True,
)


class GroupForm(forms.ModelForm):
    class Meta:
        model = ValueListGroup
        fields = ["name", "order"]


PANEL = screens.ListScreen(
    key="t.panel", title="Panel groups", help_key="getting-around.lists-and-columns",
    columns=[screens.Column("name", "Name"), screens.Column("order", "Order", numeric=True)],
    default_columns=["name"],
    model="core.ValueListGroup", panel_form="sara.core.tests.urls_lists.GroupForm",
)


def _qs():
    return ValueListGroup.objects.exclude(name="General")


def groups(request):
    return lists.serve(request, GROUPS, _qs())


def panel(request):
    return lists.serve(request, PANEL, _qs())


urlpatterns = [
    path("t/groups/", groups, name="t_groups"),
    path("t/panel/", panel, name="t_panel"),
    path("", include("sara.urls")),
]


def _impact(kind, node, to):
    count = node.asset_classes.count() if kind == "group" else 1
    return [{"label": "Classes moved", "count": count, "names": []}]


TREE = screens.TreeScreen(
    key="t.tree", title="Test tree", help_key="getting-around.lists-and-columns",
    group_model="core.ClassGroup", parent_field="parent", group_order_field="order",
    leaf_model="core.AssetClass", leaf_parent_field="group",
    group_editable=("name",), leaf_editable=("name", "requires_barcode"), impact=_impact,
)


def tree(request):
    from sara.core import trees

    return trees.serve_tree(request, TREE)


urlpatterns.insert(0, path("t/tree/", tree, name="t_tree"))
