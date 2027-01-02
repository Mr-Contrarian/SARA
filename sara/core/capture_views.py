"""Capture next visit (stage 4a9 A4): the assets that still need details captured on site, per site.

What is missing is worked out by `sara.core.capture` each time; nothing is stored, so the list shrinks by itself
when a return brings the values in.
"""
from collections import Counter
from io import BytesIO

from django.http import HttpResponse
from django.urls import reverse
from django.utils.html import format_html, format_html_join

from . import capture, filterbar, screens
from .fields import role_keys
from .models import Asset, AssetClass, ClassGroup, Location, Site
from .roles import require_perm
from .screens import Column, ListScreen

CAPTURE = ListScreen(
    key="core.capture_next_visit", title="Capture next visit", help_key="capture-next-visit.overview",
    columns=[Column("site", "Site"), Column("location", "Location"), Column("asset_class", "Class"),
             Column("description", "Description"), Column("barcode", "Barcode"), Column("missing", "What is missing")],
    default_columns=["site", "location", "asset_class", "description", "barcode", "missing"],
)
try:
    screens.get(CAPTURE.key)
except KeyError:
    screens.register(CAPTURE)


def needing_capture(site_id=None, group_id=None, class_id=None, levels=(), missing="", assets=None):
    """[(asset, [labels])] for the assets that need capture, narrowed by the filters (blank = any)."""
    qs = assets if assets is not None else Asset.objects.filter(status=Asset.Status.ACTIVE)
    qs = qs.select_related("site", "location", "asset_class__group")
    if site_id:
        qs = qs.filter(site_id=site_id)
    if class_id:
        qs = qs.filter(asset_class_id=class_id)
    if group_id:
        group = ClassGroup.objects.filter(pk=group_id).first()
        if group is not None:
            qs = qs.filter(asset_class__group_id__in={group.pk} | group.descendant_ids())
    for i, value in enumerate(levels, start=1):
        if value:
            qs = qs.filter(**{f"location__level{i}": value})
    rules = capture.Rules()
    out = []
    for a in qs.order_by("site__code", "location__level1", "location__level2", "location__level3",
                         "location__level4", "asset_class__name", "asset_ref"):
        labels = rules.missing(a)
        if labels and (not missing or missing in labels):
            out.append((a, labels))
    return out


def count_for_user(user) -> int:
    """How many active assets need capture (the Home tile; every site the user can see)."""
    if not user.has_perm("core.view_asset"):
        return 0
    return len(needing_capture())


def _row(a, labels, keys):
    """One list row; `keys` is {role: field key}, looked up once per request (fields.role_keys)."""
    values = a.values or {}
    return {"site": a.site.code, "location": " / ".join(a.location.path()), "asset_class": a.asset_class.name,
            "description": str(values.get(keys.get("description", ""), "") or ""),
            "barcode": str(values.get(keys.get("barcode", ""), "") or ""), "missing": ", ".join(labels),
            "url": reverse("asset_record", args=[a.pk])}


@require_perm("core.view_asset")
def capture_next_visit(request):
    site_id = request.GET.get("site", "")
    site = Site.objects.filter(pk=site_id).first() if site_id.isdigit() else None
    selects = [filterbar.Select("site", "Site", [(s.pk, s.code) for s in Site.objects.all()])]
    if site:
        for i, name in enumerate(site.level_names(), start=1):
            if (name or "").strip():
                vals = sorted(set(Location.objects.filter(site=site).values_list(f"level{i}", flat=True)) - {""})
                selects.append(filterbar.Select(f"level{i}", name, [(v, v) for v in vals]))
    selects += [filterbar.Select("group", "Class group", [(g.pk, g.name) for g in ClassGroup.objects.all()]),
                filterbar.Select("asset_class", "Class", [(c.pk, c.name) for c in AssetClass.objects.all()])]
    everything = needing_capture(site_id=site.pk if site else None)
    counts = Counter(label for _, labels in everything for label in labels)
    selects.append(filterbar.Select("missing", "Missing", [(k, f"{k} ({n})") for k, n in sorted(counts.items())]))
    bar = filterbar.Bar(request, selects, text=False)
    found = needing_capture(site_id=site.pk if site else None, group_id=bar.int("group"),
                            class_id=bar.int("asset_class"),
                            levels=[bar[f"level{i}"] for i in range(1, 5)], missing=bar["missing"])
    keys = role_keys()
    if request.GET.get("export") == "xlsx":
        return _export(found, keys)
    summary = format_html(
        '<p class="capture-counts">{} asset(s) need capture. {}</p>', len(found),
        format_html_join(" ", "<span>{}: {}</span>", sorted(counts.items())))
    export = request.get_full_path() + ("&" if request.GET else "?") + "export=xlsx"
    actions = [{"label": "Export to Excel", "url": export, "method": "get"}]
    return screens.render_list(
        request, CAPTURE, [_row(a, labels, keys) for a, labels in found],
        filters_html=format_html("{}{}", bar.html(), summary), actions=actions,
        empty="Nothing needs capturing.", crumbs=[("Home", "/")])


def _export(found, keys):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Capture next visit"
    ws.append(["Site", "Location", "Class", "Description", "Barcode", "What is missing"])
    for a, labels in found:
        r = _row(a, labels, keys)
        ws.append([r["site"], r["location"], r["asset_class"], r["description"], r["barcode"], r["missing"]])
    buf = BytesIO()
    wb.save(buf)
    resp = HttpResponse(buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = 'attachment; filename="capture-next-visit.xlsx"'
    return resp
