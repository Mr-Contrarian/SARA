"""Asset lookup (4a8 Part B): find an asset by a typed or scanned value, or by site > location levels > class, and
show its card. Works on a phone-width screen. A Viewer sees customer fields only."""
from django.http import Http404
from django.shortcuts import render
from django.urls import reverse

import sara.modules.returns.api as returns_api
from sara.core import fields as core_fields, registry
from sara.core.models import Asset, Defect, Field, Location, Site
from sara.core.roles import require_perm

from .views import audience, is_admin

FIND_ROLES = ("barcode", "site_ref", "serial", "client_asset_id")  # the order the find tries them in
OPEN_DEFECTS = (Defect.Status.OPEN, Defect.Status.QUOTED, Defect.Status.APPROVED)
MAX_LIST = 50


def _assets():
    return Asset.objects.select_related("site", "location", "asset_class")


def find(value: str) -> list[Asset]:
    """Assets whose barcode, else site asset ref, else serial, else client asset ID equals `value` exactly (ignoring
    case). The first role with any match decides, so a barcode always beats a serial that happens to equal it."""
    value = value.strip()
    if not value:
        return []
    keys = core_fields.role_keys()
    for role in FIND_ROLES:
        key = keys.get(role)
        if not key:
            continue
        found = list(_assets().filter(**{f"values__{key}__iexact": value}).order_by("asset_ref"))
        if found:
            return found
    return []


def _customer_only(request) -> bool:
    return audience(request) == "customer"


def _describe(assets, customer: bool) -> list[dict]:
    """Short list rows: location, class, description, barcode (internal-audience fields are left out for customers)."""
    keys = core_fields.role_keys()
    shown = {}
    for role in ("description", "barcode"):
        f = Field.objects.filter(active=True, role=role).first()
        shown[role] = f.key if f and not (customer and f.audience != Field.Audience.CUSTOMER) else None
    out = []
    for a in assets:
        values = a.values or {}
        out.append({"pk": a.pk, "site": a.site.code, "location": " / ".join(a.location.path()), "class": a.asset_class.name,
                    "description": str(values.get(shown["description"], "") or "") if shown["description"] else "",
                    "barcode": str(values.get(shown["barcode"], "") or "") if shown["barcode"] else ""})
    return out


def _page(request, assets, customer):
    """One page (50) of a long result list, with Previous/Next links that keep the other query parameters."""
    pages = max(1, -(-len(assets) // MAX_LIST))
    raw = request.GET.get("page", "1")
    page = min(max(int(raw) if raw.isdigit() else 1, 1), pages)
    rows = _describe(assets[(page - 1) * MAX_LIST:page * MAX_LIST], customer)
    if pages == 1:
        return rows, None

    def link(n):
        q = request.GET.copy()
        q["page"] = n
        return "?" + q.urlencode()

    return rows, {"page": page, "pages": pages, "previous": link(page - 1) if page > 1 else "",
                  "next": link(page + 1) if page < pages else ""}


def _select(request, name, choices, label):
    return {"name": name, "label": label, "choices": choices, "value": request.GET.get(name, "")}


def _linked_filters(request):
    """Site > each level of the site's own names > class, each list limited to the choice above it."""
    filters = [_select(request, "site", [(str(s.pk), f"{s.code} {s.name}") for s in Site.objects.all()], "Site")]
    site_id = request.GET.get("site", "")
    site = Site.objects.filter(pk=site_id).first() if site_id.isdigit() else None
    assets = Asset.objects.none()
    if site:
        locations = Location.objects.filter(site=site)
        for i, name in enumerate(site.level_names(), start=1):
            if not name:
                continue
            values = sorted(set(locations.values_list(f"level{i}", flat=True)) - {""})
            filters.append(_select(request, f"level{i}", [(v, v) for v in values], name))
            chosen = request.GET.get(f"level{i}", "")
            if chosen:
                locations = locations.filter(**{f"level{i}": chosen})
        assets = Asset.objects.filter(location__in=locations)
        classes = sorted({(str(c.pk), c.name) for c in
                          {a.asset_class for a in assets.select_related("asset_class")}}, key=lambda c: c[1])
        filters.append(_select(request, "class", classes, "Class"))
    return filters, site, assets


def _card(request, asset: Asset) -> dict:
    customer = _customer_only(request)
    api = registry.module_api("report_layouts")
    card = api.lookup_card(asset.pk, admin=is_admin(request.user), customer=customer)
    site = asset.site
    loc = asset.location
    levels = [(name, value) for name, value in zip(site.level_names(), (loc.level1, loc.level2, loc.level3, loc.level4))
              if name and value]
    defects = Defect.objects.filter(asset=asset, status__in=OPEN_DEFECTS).select_related("severity").order_by("severity__rank", "-created_at")
    served = returns_api.last_result(asset.pk)
    text = " / ".join([site.name] + [f"{name}: {value}" for name, value in levels])
    return {"asset": asset, "site": site, "levels": levels, "location_text": text, **card,
            "defects": [{"severity": d.severity.name, "description": d.description, "raised": d.created_at.date()} for d in defects],
            "served": served, "record_url": reverse("asset_record", args=[asset.pk]) if not customer else ""}


@require_perm("core.view_asset")
def lookup(request):
    customer = _customer_only(request)
    q = request.GET.get("find", "").strip()
    card = None
    results, note, paging = [], "", None
    if request.GET.get("asset", "").isdigit():
        asset = _assets().filter(pk=request.GET["asset"]).first()
        if asset is None:
            raise Http404("That asset does not exist.")
        card = _card(request, asset)
    elif q:
        found = find(q)
        if len(found) == 1:
            card = _card(request, found[0])
        elif found:
            results, paging = _page(request, found, customer)
            note = f"{len(found)} assets match '{q}'."
        else:
            note = f"No asset has '{q}' as its barcode, site asset ref, serial or client asset ID."
    filters, site, assets = _linked_filters(request)
    if not q and card is None and site:
        cls = request.GET.get("class", "")
        if cls.isdigit():
            assets = assets.filter(asset_class_id=int(cls))
        if any(request.GET.get(k) for k in ("level1", "level2", "level3", "level4", "class")):
            listed = list(assets.select_related("site", "location", "asset_class").order_by(
                "location__level1", "location__level2", "location__level3", "location__level4", "asset_class__name",
                "asset_ref"))
            results, paging = _page(request, listed, customer)
            note = f"{len(listed)} assets." if listed else "No assets match those filters."
    return render(request, "reports/lookup.html", {"find": q, "filters": filters, "results": results, "note": note,
                                                   "card": card, "customer": customer, "paging": paging})
