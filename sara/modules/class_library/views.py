"""Setup screens of the class library, on the shell (stage 4b-1 section 2)."""
from django.db.models import Count
from django.shortcuts import get_object_or_404
from django.urls import reverse

from sara.core import lists, trees
from sara.core.models import Field, Frequency, ValueList, ValueListGroup
from sara.core.roles import require_perm

from .screens import (CLASS_TREE, FIELDS, FREQUENCIES, VALUE_LIST_GROUPS, VALUE_LIST_ITEMS, VALUE_LISTS,
                      register_all)
from .stores import FieldStore

register_all()


@require_perm("core.view_classgroup")
def class_tree(request):
    return trees.serve_tree(request, CLASS_TREE)


@require_perm("core.view_field")
def fields(request):
    store = FieldStore(FIELDS, Field.objects.prefetch_related("applies_to_groups").select_related("value_list"))
    return lists.serve(request, FIELDS, store, empty="No fields yet. Add one below.")


@require_perm("core.view_valuelist")
def value_lists(request):
    qs = ValueList.objects.select_related("group").annotate(n_items=Count("items"))
    actions = [{"label": "Groups", "url": reverse("class_library:value_list_groups")}]
    return lists.serve(request, VALUE_LISTS, qs, actions=actions, empty="No value lists yet. Add one below.")


@require_perm("core.view_valuelistgroup")
def value_list_groups(request):
    qs = ValueListGroup.objects.annotate(n_lists=Count("lists"))
    crumbs = [("Value lists", reverse("class_library:value_lists"))]
    return lists.serve(request, VALUE_LIST_GROUPS, qs, crumbs=crumbs)


@require_perm("core.view_valuelistitem")
def value_list_items(request, pk):
    value_list = get_object_or_404(ValueList, pk=pk)
    crumbs = [("Value lists", reverse("class_library:value_lists"))]
    return lists.serve(request, VALUE_LIST_ITEMS, value_list.items.all(), defaults={"value_list": value_list},
                       crumbs=crumbs, title=f"{value_list.name} items", empty="No items yet. Add one below.")


@require_perm("core.view_frequency")
def frequencies(request):
    return lists.serve(request, FREQUENCIES, Frequency.objects.all(), empty="No frequencies yet.")
