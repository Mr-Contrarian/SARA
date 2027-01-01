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
