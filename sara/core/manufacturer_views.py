"""The Manufacturers screen (stage 4b-2 section 2): list, add, Mark reviewed, Merge into, Rename."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Q
from django.middleware.csrf import get_token
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html

from . import filterbar, lists, manufacturers, screens
from .models import Manufacturer, ManufacturerAlias
from .roles import require_perm
from .screens import Column, ListScreen

HELP = "manufacturers.using-the-manufacturers-screen"

MANUFACTURERS = ListScreen(
    key="core.manufacturers", title="Manufacturers", help_key=HELP,
    columns=[Column("name", "Make"), Column("aliases", "Aliases"), Column("assets", "Assets", numeric=True),
             Column("review", "Needs review"), Column("actions", "Actions")],
    default_columns=["name", "aliases", "assets", "review", "actions"],
    model="core.Manufacturer", can_add=True, add_fields=("name",),
    row_url=lambda o: reverse("manufacturer_rename", args=[o.pk]),
    display={
        "aliases": lambda o: ", ".join(a.alias for a in o.aliases.all()),
        "assets": lambda o: manufacturers.asset_counts().get(o.name.strip().lower(), 0),
        "review": lambda o: format_html(
            '<span class="tag">Needs review</span> <input type="checkbox" name="ids" value="{}" form="review-form" '
            'aria-label="Select {}">', o.pk, o.name) if o.needs_review else "",
        "actions": lambda o: format_html(
            '<a href="{}">Add alias</a> <a href="{}">Merge into...</a>{}', reverse("manufacturer_alias", args=[o.pk]),
            reverse("manufacturer_merge", args=[o.pk]),
            format_html(' <button type="submit" form="review-form" name="ids" value="{}" class="btn btn-small">'
                        "Mark reviewed</button>", o.pk) if o.needs_review else ""),
    },
)

try:
    screens.get(MANUFACTURERS.key)
except KeyError:
    screens.register(MANUFACTURERS)


@require_perm("core.view_manufacturer")
def manufacturer_list(request):
    if request.method == "POST" and request.POST.get("_action") == "review":
        if not request.user.has_perm("core.change_manufacturer"):
            raise PermissionDenied
        ids = [int(x) for x in request.POST.getlist("ids") if x.isdigit()]
        n = manufacturers.mark_reviewed(Manufacturer.objects.filter(pk__in=ids))
        messages.success(request, f"Marked {n} make(s) as reviewed." if n else "Nothing to mark: none were flagged.")
        return redirect(request.get_full_path())
    bar = filterbar.Bar(request, [filterbar.Select("review", "Needs review", [("yes", "Needs review")])],
                        text_label="Search makes")
    qs = Manufacturer.objects.prefetch_related("aliases")
    if bar.text:
        qs = qs.filter(Q(name__icontains=bar.text) | Q(aliases__alias__icontains=bar.text)).distinct()
    if bar["review"] == "yes":
        qs = qs.filter(needs_review=True)
    form = format_html(
        '<form method="post" id="review-form"><input type="hidden" name="csrfmiddlewaretoken" value="{}">'
        '<input type="hidden" name="_action" value="review">'
        '<button type="submit" class="btn btn-small">Mark ticked as reviewed</button></form>', get_token(request))
    html = format_html("{}{}", bar.html(), form if request.user.has_perm("core.change_manufacturer") else "")
    return lists.serve(request, MANUFACTURERS, qs, filters_html=html, empty="No makes match.")


def _page(request, title, mode, manufacturer, **extra):
    return render(request, "sara/manufacturer_action.html", {
        "mode": mode, "manufacturer": manufacturer, "title": title,
        "crumbs": [("Manufacturers", reverse("manufacturers"))], "crumb_here": title, **extra,
    })


@require_perm("core.change_manufacturer")
def manufacturer_rename(request, pk):
    m = get_object_or_404(Manufacturer, pk=pk)
    new = m.name
    count = manufacturers.asset_count(m)
    if request.method == "POST":
        new = request.POST.get("name", "")
        try:
            moved = manufacturers.rename(m, new)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"Renamed to {new.strip()}; {moved} asset(s) updated. "
                                      "The old spelling is kept as an alias.")
            return redirect("manufacturers")
    return _page(request, f"Rename {m.name}", "rename", m, value=new, count=count)


@require_perm("core.change_manufacturer")
def manufacturer_merge(request, pk):
    m = get_object_or_404(Manufacturer, pk=pk)
    candidates = Manufacturer.objects.exclude(pk=m.pk)
    raw = request.POST.get("to") if request.method == "POST" else request.GET.get("to")
    target = candidates.filter(pk=raw).first() if raw and str(raw).isdigit() else None
    count = manufacturers.asset_count(m)
    if request.method == "POST" and target is not None:
        try:
            moved = manufacturers.merge(m, target, request.POST.get("remember") == "on")
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"Merged {m.name} into {target.name}; {moved} asset(s) moved.")
            return redirect("manufacturers")
    elif request.method == "POST":
        messages.error(request, "Choose the make to merge into.")
    return _page(request, f"Merge {m.name}", "merge", m, candidates=candidates, target=target, count=count,
                 remember=request.method != "POST" or request.POST.get("remember") == "on")


@require_perm("core.change_manufacturer")
def manufacturer_alias(request, pk):
    """Add one alias to a make (4a11 C2): not another make's name or alias. Merge stays as it is."""
    m = get_object_or_404(Manufacturer, pk=pk)
    text = ""
    if request.method == "POST":
        text = " ".join(request.POST.get("alias", "").split())
        try:
            ManufacturerAlias(manufacturer=m, alias=text).save()
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
        else:
            messages.success(request, f"{text} is now an alias of {m.name}.")
            return redirect("manufacturers")
    return _page(request, f"Add alias to {m.name}", "alias", m, value=text, count=manufacturers.asset_count(m))
