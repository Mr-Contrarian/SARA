"""Assets > Outstanding from import (stage 4a11 A3): the held rows of a site, and assigning or discarding them."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from sara.core.models import Site
from sara.core.roles import require_perm

from . import held, picker
from .models import HeldRow, ImportRun
from .resolve import groups_under

CHANGE = "register_import.change_importrun"
KINDS = [("subsystem", "Subsystem not known"), ("class", "Class not known"), ("list_value", "List value not known")]


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


@require_perm(CHANGE)
@require_http_methods(["GET", "POST"])
def outstanding(request):
    params = request.POST if request.method == "POST" else request.GET
    counts = {}
    for site_id in HeldRow.objects.filter(state=HeldRow.State.HELD).values_list("run__site_id", flat=True):
        counts[site_id] = counts.get(site_id, 0) + 1
    sites = list(Site.objects.filter(pk__in=counts).order_by("code"))
    for s in sites:
        s.held_count = counts[s.pk]
    site = next((s for s in sites if s.pk == _int(params.get("site"))), None) or (sites[0] if len(sites) == 1 else None)
    ctx = {"sites": sites, "site": site, "kinds": KINDS,
           "crumbs": [("Home", "/")]}
    if site is None:
        return render(request, "register_import/outstanding.html", ctx)

    ticked = {_int(v) for v in params.getlist("rows")}
    choice = {"sub_id": _int(params.get("a_sub")), "class_id": _int(params.get("a_class")),
              "new_name": params.get("new_name", ""), "new_group": _int(params.get("new_group")),
              "item": params.get("item", ""), "add_item": bool(params.get("add_item"))}
    error = ""
    if request.method == "POST" and not params.get("pick"):
        chosen = list(HeldRow.objects.filter(pk__in=ticked, run__site=site).select_related("run", "run__mapping",
                                                                                           "run__site"))
        try:
            if params.get("do") == "discard":
                n = held.discard(chosen, params.get("reason"))
                messages.success(request, f"{n} held row(s) discarded.")
            else:
                done, left = held.assign(chosen, choice, request.user, remember=bool(params.get("remember")))
                messages.success(request, f"{done} row(s) assigned and imported"
                                          + (f"; {left} still open." if left else "."))
            return redirect(reverse("register_import:outstanding") + f"?site={site.pk}")
        except ValidationError as exc:
            error = " ".join(exc.messages)

    filters = {"run": _int(params.get("run")), "kind": params.get("kind", ""), "subsystem": params.get("subsystem", ""),
               "class_text": params.get("class_text", ""), "q": params.get("q", "")}
    rows = held.outstanding(site, run_id=filters["run"], kind=filters["kind"], subsystem=filters["subsystem"],
                            class_text=filters["class_text"], q=filters["q"])
    subsystems, by_sub = picker.class_map()
    ctx.update(
        rows=rows, filters=filters, error=error, ticked=ticked,
        runs=ImportRun.objects.filter(site=site, held_rows__state=HeldRow.State.HELD).distinct().order_by("-pk"),
        picker=picker.picker_context(subsystems, by_sub, "a", choice["sub_id"], choice["class_id"]),
        class_map=by_sub, choice=choice, list_fields=held.list_fields_open(rows),
        groups=[(g.pk, g.path(), g.path().split(" / ")[0]) for g in groups_under(None)],
        group_roots=list(dict.fromkeys(g.path().split(" / ")[0] for g in groups_under(None))),
        can_create_class=request.user.has_perm("core.add_assetclass"),
        can_add_item=request.user.has_perm("core.add_valuelistitem"))
    return render(request, "register_import/outstanding.html", ctx)
