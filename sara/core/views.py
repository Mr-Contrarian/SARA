from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from . import guide, registry
from .models import UserProfile

CORE_SECTIONS = [
    {
        "name": "Clients and contracts",
        "help_key": "contract-builder.clients-and-contracts",
        "menu": [("Clients", "admin:core_client_changelist"), ("Contracts", "admin:core_contract_changelist")],
    },
    {
        "name": "Sites and locations",
        "help_key": "contract-builder.sites-and-locations",
        "menu": [("Sites", "admin:core_site_changelist"), ("Locations", "admin:core_location_changelist")],
    },
    {
        "name": "Assets",
        "help_key": "asset-register.assets",
        "menu": [
            ("Assets", "admin:core_asset_changelist"),
            ("Manufacturers", "admin:core_manufacturer_changelist"),
            ("Technicians", "admin:core_technician_changelist"),
        ],
    },
    {
        "name": "Severity scales",
        "help_key": "severity-scales.scales-and-levels",
        "menu": [("Severity scales", "admin:core_severityscale_changelist")],
    },
]


def resolve_menu(items):
    out = []
    for label, target in items:
        try:
            url = reverse(target)
        except NoReverseMatch:
            url = target
        out.append({"label": label, "url": url})
    return out


@login_required
def setup_home(request):
    sections = [{**s, "menu": resolve_menu(s["menu"])} for s in CORE_SECTIONS]
    module_sections = [
        {"name": m["name"], "help_key": m["help_key"], "menu": resolve_menu(m["menu"])}
        for m in registry.modules()
    ]
    return render(request, "sara/setup.html", {"core_sections": sections, "module_sections": module_sections})


@login_required
def help_index(request):
    pages = []
    for page in guide.GUIDE_PAGES:
        text = guide.read_page(page)
        if text is not None:
            pages.append({"page": page, "title": guide.page_title(text)})
    return render(request, "sara/help_index.html", {"pages": pages})


@login_required
def help_page(request, page):
    text = guide.read_page(page)
    if text is None:
        raise Http404("No such guide page")
    return render(
        request,
        "sara/help_page.html",
        {"page": page, "title": guide.page_title(text), "body": guide.render(text)},
    )


@login_required
@require_POST
def help_mode_toggle(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    profile.help_mode = not profile.help_mode
    profile.save()
    target = request.POST.get("next") or request.headers.get("referer") or ""
    if not url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        target = reverse("setup_home")
    return redirect(target)
