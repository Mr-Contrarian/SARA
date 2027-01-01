"""Contracts-section screens owned by core on the shell (stage 4b-2 section 1)."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.html import format_html

from . import filterbar, lists, locations, registry, screens
from .contract_forms import AssetDetailsForm
from .contract_screens import ASSETS, CLASS_CODES, CLIENTS, CONTRACTS, LOCATIONS, SITES, register_all
from .fields import role_keys
from .models import (Asset, AssetClass, AuditEntry, Client, ClientClassCode, ClassGroup, Contract, Defect, Location,
                     Site)
from .roles import require_perm
from .screens import Panel, RecordScreen

register_all()


def _options(qs, label=str):
    return [(o.pk, label(o)) for o in qs]


# ---- clients, contracts, sites ----

@require_perm("core.view_client")
def clients(request):
    bar = filterbar.Bar(request, text_label="Search clients")
    qs = Client.objects.all()
    if bar.text:
        qs = qs.filter(Q(code__icontains=bar.text) | Q(name__icontains=bar.text))
    return lists.serve(request, CLIENTS, qs, filters_html=bar.html(), empty="No clients yet.")


def _group_top(groups):
    """{group pk: name of its top-level group}, from one dict of parents."""
    parent = {g.pk: g.parent_id for g in groups}
    names = {g.pk: g.name for g in groups}
    out = {}
    for pk in parent:
        top, seen = pk, {pk}
        while parent[top] is not None and parent[top] not in seen:
            top = parent[top]
            seen.add(top)
        out[pk] = names[top]
    return out


class ClassCodeStore(lists.ModelStore):
    """Rows sorted by client, subsystem, then class; the Subsystem / Class cell."""

    def objects(self):
        groups = list(ClassGroup.objects.all())
        tops = _group_top(groups)
        rows = list(self.qs)
        for r in rows:
            gid = r.asset_class.group_id if r.asset_class_id else r.class_group_id
            r.subsystem_name = tops.get(gid, "")
        rows.sort(key=lambda r: (r.client.code, r.subsystem_name, r.asset_class.name if r.asset_class_id else "",
                                 r.class_group.name if r.class_group_id else "", r.code))
        return rows

    def pks(self):
        return [o.pk for o in self.objects()]


@require_perm("core.view_clientclasscode")
def class_codes(request):
    bar = filterbar.Bar(request, [filterbar.Select("client", "Client", _options(Client.objects.all(),
                                                                               lambda c: c.code))],
                        text_label="Search code or class")
    qs = ClientClassCode.objects.select_related("client", "class_group", "asset_class")
    if bar.int("client"):
        qs = qs.filter(client_id=bar.int("client"))
    if bar.text:
        qs = qs.filter(Q(code__icontains=bar.text) | Q(asset_class__name__icontains=bar.text)
                       | Q(class_group__name__icontains=bar.text))
    defaults = {"client_id": bar.int("client")} if bar.int("client") else None
    store = ClassCodeStore(CLASS_CODES, qs, defaults)
    return lists.serve(request, CLASS_CODES, store, filters_html=bar.html(), empty="No client class codes match.")


@require_perm("core.view_contract")
def contracts(request):
    bar = filterbar.Bar(request, [filterbar.Select("client", "Client", _options(Client.objects.all(),
                                                                               lambda c: c.code)),
                                  filterbar.Select("status", "Status", Contract.Status.choices)],
                        text_label="Search contracts")
    qs = Contract.objects.select_related("client", "defect_category_list")
    if bar.int("client"):
        qs = qs.filter(client_id=bar.int("client"))
    if bar["status"]:
        qs = qs.filter(status=bar["status"])
    if bar.text:
        qs = qs.filter(Q(number__icontains=bar.text) | Q(name__icontains=bar.text))
    return lists.serve(request, CONTRACTS, qs, filters_html=bar.html(), empty="No contracts match.")


@require_perm("core.view_site")
def sites(request):
    bar = filterbar.Bar(request, [filterbar.Select("client", "Client", _options(Client.objects.all(),
                                                                               lambda c: c.code))],
                        text_label="Search sites")
    qs = Site.objects.select_related("client")
    if bar.int("client"):
        qs = qs.filter(client_id=bar.int("client"))
    if bar.text:
        qs = qs.filter(Q(code__icontains=bar.text) | Q(name__icontains=bar.text))
    return lists.serve(request, SITES, qs, filters_html=bar.html(), empty="No sites match.")


# ---- locations ----

REFUSED_LOCATION = "Assets or work order rules still use this location. Move or remove them first."


class LocationStore(lists.ModelStore):
    """A level cell renames that level on every location below it (the tree stays one tree)."""

    def save(self, form):
        obj = form.instance
        if obj.pk is None:
            return super().save(form)
        key = next(iter(form.fields))
        old = Location.objects.get(pk=obj.pk)
        level = int(key[-1])
        new = (form.cleaned_data.get(key) or "").strip()
        if level > 1 and not getattr(old, f"level{level - 1}"):
            raise ValidationError("Fill the levels above first.")
        if not getattr(old, key) and new:
            # filling a blank level of a leaf: a plain save, the model checks gaps and clashes
            setattr(old, key, new)
            old.full_clean()
            old.save()
            return old
        path = tuple(getattr(old, f"level{i}") for i in range(1, level + 1))
        locations.rename_level(old.site_id, level, path, new)
        return old

    def objects(self):
        rows = list(self.qs)
        rows.sort(key=lambda r: (r.level1.lower(), r.level2.lower(), r.level3.lower(), r.level4.lower()))
        return rows

    def pks(self):
        return [o.pk for o in self.objects()]

    def delete(self, obj):
        if obj.work_order_rules.exists():
            raise ValidationError(REFUSED_LOCATION)
        obj.delete()


@require_perm("core.view_location")
def locations_list(request):
    site_id = request.GET.get("site", "")
    all_sites = list(Site.objects.select_related("client"))
    bar = filterbar.Bar(request, [filterbar.Select("site", "Site", [(s.pk, f"{s.client.code} {s}") for s in all_sites],
                                                   any_label="Choose a site")], text_label="Search locations")
    site = next((s for s in all_sites if str(s.pk) == site_id), None)
    if site is None:
        return lists.serve(request, LOCATIONS, Location.objects.none(), filters_html=bar.html(),
                           empty="Choose a site to see its locations.")
    qs = Location.objects.filter(site=site)
    if bar.text:
        qs = qs.filter(Q(level1__icontains=bar.text) | Q(level2__icontains=bar.text)
                       | Q(level3__icontains=bar.text) | Q(level4__icontains=bar.text))
    store = LocationStore(LOCATIONS, qs, {"site": site})
    intro = format_html("<p>Levels on this site: {}. Renaming a level renames it everywhere below it.</p>",
                        " / ".join(n for n in site.level_names() if n))
    return lists.serve(request, LOCATIONS, store, filters_html=format_html("{}{}", bar.html(), intro),
                       empty="No locations on this site yet.", title=f"Locations - {site.code}")


def location_subtree(location):
    """Rows at or below this location (same site, same path prefix)."""
    filters = {f"level{i}": getattr(location, f"level{i}") for i in range(1, 5) if getattr(location, f"level{i}")}
    return Location.objects.filter(site_id=location.site_id, **filters)


def _depth(location):
    return len(location.path())


def move_plan(location, parent):
    """(changes, problems, impact) of moving `location` (and everything below it) under `parent` (None: top).

    changes is [(row, new level tuple)]; problems are plain sentences; impact is [{"label", "count"}]."""
    rows = list(location_subtree(location).order_by("level1", "level2", "level3", "level4"))
    depth = _depth(location)
    new_prefix = parent.path() if parent else ()
    problems, changes = [], []
    if parent is not None:
        if parent.site_id != location.site_id:
            problems.append("The new parent is on another site.")
        if parent.pk == location.pk or (parent.path()[:depth] == location.path() and _depth(parent) >= depth):
            problems.append("A location cannot move inside itself.")
    for row in rows:
        levels = new_prefix + row.path()[depth - 1:]
        if len(levels) > 4:
            problems.append("The move would need more than four levels.")
            break
        changes.append((row, levels + ("",) * (4 - len(levels))))
    taken = {r.path() for r in Location.objects.filter(site_id=location.site_id)} - {r.path() for r in rows}
    for row, levels in changes:
        if tuple(x for x in levels if x) in taken:
            problems.append(f"{' / '.join(x for x in levels if x)} already exists on this site.")
            break
    for row, levels in changes:
        if row.work_order_rules.exists() and len([x for x in levels if x]) > 2:
            problems.append("A work order rule is scoped to this location; a rule scope must stay at level 1 or 2.")
            break
    impact = [
        {"label": "Locations that move (including this one)", "count": len(rows)},
        {"label": "Child locations", "count": max(len(rows) - 1, 0)},
        {"label": "Assets in these locations", "count": Asset.objects.filter(location__in=rows).count()},
        {"label": "Work order rules scoped to these locations",
         "count": sum(r.work_order_rules.count() for r in rows)},
    ]
    return changes, problems, impact


@require_perm("core.change_location")
def location_move(request, pk):
    location = get_object_or_404(Location, pk=pk)
    depth = _depth(location)
    candidates = [
        l for l in Location.objects.filter(site_id=location.site_id).exclude(pk=location.pk)
        if _depth(l) < 4
    ]
    raw = request.POST.get("to") if request.method == "POST" else request.GET.get("to")
    parent = None
    chosen = raw not in (None, "")
    if raw not in (None, "", "top"):
        parent = get_object_or_404(Location, pk=raw, site_id=location.site_id)
    changes = problems = impact = None
    if chosen:
        changes, problems, impact = move_plan(location, parent)
    if request.method == "POST" and chosen:
        if problems:
            messages.error(request, " ".join(problems))
        else:
            try:
                with transaction.atomic():
                    for row, levels in changes:
                        for i, v in enumerate(levels, start=1):
                            setattr(row, f"level{i}", v)
                        row.full_clean()
                        row.save()
            except ValidationError as exc:
                messages.error(request, " ".join(exc.messages))
            else:
                messages.success(request, f"Moved {len(changes)} location(s).")
                return redirect(f"{reverse('locations')}?site={location.site_id}")
    return render(request, "sara/location_move.html", {
        "location": location, "candidates": candidates, "parent": parent, "chosen": chosen,
        "problems": problems, "impact": impact, "title": f"Move {location}",
        "crumbs": [("Locations", f"{reverse('locations')}?site={location.site_id}")], "crumb_here": f"Move {location}",
        "depth": depth,
    })


# ---- assets ----

ASSET_RECORD = RecordScreen(key="core.asset_record", panels=[
    Panel("details", "Details", "sara/asset_panels/details.html", required=True,
          help_key="locations-and-assets.using-the-asset-record"),
    Panel("history", "History", "sara/asset_panels/history.html"),
    Panel("defects", "Defects", "sara/asset_panels/defects.html"),
    Panel("audit", "Audit", "sara/asset_panels/audit.html"),
])
try:
    screens.get(ASSET_RECORD.key)
except KeyError:
    screens.register(ASSET_RECORD)


class AssetStore(lists.ModelStore):
    """Asset rows with the field roles resolved once for the whole list (not once per cell)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.role_keys = role_keys()

    def _tag(self, rows):
        for asset in rows:
            asset._role_keys = self.role_keys
        return rows

    def objects(self):
        return self._tag(super().objects())


def _distinct_values(key):
    """The distinct non-empty values stored under one field key, sorted (one query)."""
    if not key:
        return []
    rows = Asset.objects.values_list(f"values__{key}", flat=True).distinct()
    return sorted({str(v) for v in rows if v not in (None, "")})


@require_perm("core.view_asset")
def assets(request):
    sites_ = list(Site.objects.select_related("client"))
    classes = list(AssetClass.objects.select_related("group"))
    keys = role_keys()
    makes = _distinct_values(keys.get("manufacturer"))
    models_ = _distinct_values(keys.get("model"))
    bar = filterbar.Bar(request, [
        filterbar.Select("site", "Site", [(s.pk, s.code) for s in sites_]),
        filterbar.Select("level1", "Level 1", []),
        filterbar.Select("group", "Group", _options(ClassGroup.objects.all(), lambda g: g.name)),
        filterbar.Select("asset_class", "Class", _options(classes, lambda c: c.name)),
        filterbar.Select("make", "Make", [(m, m) for m in makes]),
        filterbar.Select("model", "Model", [(m, m) for m in models_]),
        filterbar.Select("status", "Status", Asset.Status.choices),
    ], text_label="Search assets")
    qs = Asset.objects.select_related("site", "location", "asset_class")
    if bar.int("site"):
        qs = qs.filter(site_id=bar.int("site"))
    if bar["level1"]:
        qs = qs.filter(location__level1=bar["level1"])
    if bar.int("group"):
        qs = qs.filter(asset_class__group_id=bar.int("group"))
    if bar.int("asset_class"):
        qs = qs.filter(asset_class_id=bar.int("asset_class"))
    for name, role in (("make", "manufacturer"), ("model", "model")):
        if bar[name] and keys.get(role):
            qs = qs.filter(**{f"values__{keys[role]}": bar[name]})
    if bar["status"]:
        qs = qs.filter(status=bar["status"])
    if bar.text:
        query = Q(asset_ref__icontains=bar.text) | Q(location__level1__icontains=bar.text) \
            | Q(location__level2__icontains=bar.text) | Q(location__level3__icontains=bar.text) \
            | Q(location__level4__icontains=bar.text)
        for role in ("description", "barcode"):
            if keys.get(role):
                query |= Q(**{f"values__{keys[role]}__icontains": bar.text})
        qs = qs.filter(query)
    defaults = {}
    if request.GET.get("panel") == "new":
        if request.GET.get("asset_class", "").isdigit():
            defaults["asset_class_id"] = int(request.GET["asset_class"])
        if request.GET.get("site", "").isdigit():
            defaults["site_id"] = int(request.GET["site"])
    chooser = _add_chooser(sites_, classes) if request.user.has_perm("core.add_asset") else ""
    store = AssetStore(ASSETS, qs, defaults)
    return lists.serve(request, ASSETS, store, filters_html=format_html("{}{}", bar.html(), chooser),
                       empty="No assets match.")


def _add_chooser(sites_, classes):
    opts = lambda items: format_html_join_options(items)  # noqa: E731
    return format_html(
        '<form method="get" class="filter-bar"><input type="hidden" name="panel" value="new">'
        '<label>Add asset: site <select name="site">{}</select></label> '
        '<label>class <select name="asset_class">{}</select></label> '
        '<button type="submit" class="btn btn-small">Add asset</button></form>',
        opts([(s.pk, f"{s.client.code} {s.code}") for s in sites_]), opts([(c.pk, c.name) for c in classes]))


def format_html_join_options(items):
    from django.utils.html import format_html_join

    return format_html_join("", '<option value="{}">{}</option>', items)


def _results_for(asset):
    """The asset's round results, newest first, from the modules that declare an asset_history provider."""
    return registry.asset_history(asset.pk)


@require_perm("core.view_asset")
def asset_record(request, pk):
    asset = get_object_or_404(Asset.objects.select_related("site", "location", "asset_class", "parent"), pk=pk)
    can_change = request.user.has_perm("core.change_asset")
    form = None
    if can_change:
        if request.method == "POST" and request.POST.get("_action") == "details":
            form = AssetDetailsForm(request.POST, instance=asset)
            if lists.try_save(form, form.save):
                messages.success(request, "Saved.")
                return redirect(request.path)
        else:
            form = AssetDetailsForm(instance=asset)
    results = _results_for(asset)
    defects = Defect.objects.filter(asset=asset).select_related("severity")
    audit = AuditEntry.objects.filter(model="core.Asset", object_id=str(asset.pk)).select_related("user")[:50]
    actions = []
    if can_change and asset.status == Asset.Status.ACTIVE:
        actions = [
            {"label": "Move to...", "url": reverse("asset_move", args=[asset.pk]), "method": "get"},
            {"label": "Replace", "url": reverse("asset_replace", args=[asset.pk]), "method": "get"},
            {"label": "Retire", "url": reverse("asset_status", args=[asset.pk, "removed"]), "method": "post"},
        ]
    context = {"asset": asset, "form": form, "results": results, "defects": defects, "audit": audit,
               "can_change": can_change, "contents": asset.children.count()}
    return screens.render_record(
        request, ASSET_RECORD, context, title=f"Asset {asset.asset_ref}",
        badge={"label": asset.get_status_display(), "tone": "neutral" if asset.status == "active" else "attention"},
        actions=actions, crumbs=[("Assets", reverse("assets"))])


@require_perm("core.change_asset")
def asset_status(request, pk, status):
    """Retire (removed) or Replace (replaced by another asset) through the status rules; never a delete."""
    if request.method != "POST":
        raise Http404
    asset = get_object_or_404(Asset, pk=pk)
    if status not in (Asset.Status.REMOVED, Asset.Status.REPLACED):
        raise Http404
    if asset.status != Asset.Status.ACTIVE:
        messages.error(request, "Only an active asset can be retired or replaced.")
        return redirect("asset_record", pk=pk)
    if status == Asset.Status.REPLACED:
        ref = request.POST.get("replaced_by_ref", "").strip()
        other = Asset.objects.filter(asset_ref=ref, site_id=asset.site_id).first()
        if other is None or other.pk == asset.pk:
            messages.error(request, "Choose the asset that replaces this one, on the same site.")
            return redirect("asset_record", pk=pk)
        asset.replaced_by = other
    asset.status = status
    asset.save()
    messages.success(request, f"{asset.asset_ref} is now {asset.get_status_display().lower()}.")
    return redirect("asset_record", pk=pk)


@require_perm("core.change_asset")
def asset_move(request, pk):
    asset = get_object_or_404(Asset.objects.select_related("location", "site"), pk=pk)
    candidates = Location.objects.filter(site_id=asset.site_id).exclude(pk=asset.location_id)
    raw = request.POST.get("to") if request.method == "POST" else request.GET.get("to")
    target = Location.objects.filter(pk=raw, site_id=asset.site_id).first() if str(raw or "").isdigit() else None
    contents = _contents(asset)
    if request.method == "POST" and target is not None:
        with transaction.atomic():
            for a in [asset] + contents:
                a.location = target
                a.full_clean()
                a.save()
        messages.success(request, f"Moved {1 + len(contents)} asset(s) to {target}.")
        return redirect("asset_record", pk=pk)
    impact = None
    if target is not None:
        impact = [{"label": "Assets that move (this one and what it contains)", "count": 1 + len(contents)},
                  {"label": "Open defects on this asset", "count": Defect.objects.filter(
                      asset=asset).exclude(status=Defect.Status.CLOSED).count()}]
        impact += registry.move_impact([asset.pk] + [a.pk for a in contents], target.pk)
    return render(request, "sara/asset_move.html", {
        "asset": asset, "candidates": candidates, "target": target, "impact": impact,
        "title": f"Move {asset.asset_ref}", "crumbs": [("Assets", reverse("assets")),
                                                       (asset.asset_ref, reverse("asset_record", args=[pk]))],
        "crumb_here": "Move to..."})


@require_perm("core.change_asset")
def asset_replace(request, pk):
    """Choose the asset that replaces this one; the form posts to asset_status (the status rules decide)."""
    asset = get_object_or_404(Asset.objects.select_related("site"), pk=pk)
    if asset.status != Asset.Status.ACTIVE:
        messages.error(request, "Only an active asset can be replaced.")
        return redirect("asset_record", pk=pk)
    others = Asset.objects.filter(site_id=asset.site_id, status=Asset.Status.ACTIVE).exclude(pk=pk)
    return render(request, "sara/asset_replace.html", {
        "asset": asset, "others": others, "title": f"Replace {asset.asset_ref}",
        "crumbs": [("Assets", reverse("assets")), (asset.asset_ref, reverse("asset_record", args=[pk]))],
        "crumb_here": "Replace"})


def _contents(asset):
    out, frontier = [], [asset]
    seen = {asset.pk}
    while frontier:
        nxt = list(Asset.objects.filter(parent__in=frontier).exclude(pk__in=seen))
        seen.update(a.pk for a in nxt)
        out.extend(nxt)
        frontier = nxt
    return out
