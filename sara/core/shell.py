"""What core contributes to the shell: its menu entries, section purposes and "Needs you" providers."""

PURPOSE = {
    "setup": "Your asset model: class tree, fields, value lists.",
    "contracts": "Clients, sites, work order rules and rates.",
    "rounds": "Plan service rounds and issue workbooks.",
    "returns": "Check returned workbooks before they update the register.",
    "quotes": "Defect quotes from failed results.",
    "reports": "Register, assurance, defects and billing.",
    "admin": "Users, permissions and the audit trail.",
}

# kind -> badge tone on the Home page
KIND_TONE = {"review": "attention", "suggest": "attention", "due": "accent", "draft": "neutral"}


def _entry(section, label, url, perm):
    return {"section": section, "label": label, "url": url, "perm": perm}


CORE_MENU = [
    _entry("setup", "Manufacturers", "manufacturers", "core.view_manufacturer"),
    _entry("setup", "Severity scales", "severity_scales", "core.view_severityscale"),
    _entry("setup", "Technicians", "technicians", "core.view_technician"),
    _entry("setup", "Company details", "company_details", "core.view_companydetails"),
    _entry("setup", "Backups", "backups", "core.view_auditentry"),  # Admin only: the audit log's permission
    _entry("contracts", "Clients", "clients", "core.view_client"),
    _entry("contracts", "Client class codes", "class_codes", "core.view_clientclasscode"),
    _entry("contracts", "Contracts", "contracts", "core.view_contract"),
    _entry("contracts", "Sites", "sites", "core.view_site"),
    _entry("contracts", "Locations", "locations", "core.view_location"),
    _entry("contracts", "Assets", "assets", "core.view_asset"),
    _entry("contracts", "Capture next visit", "capture_next_visit", "core.view_asset"),
    _entry("admin", "Users", "users", "auth.view_user"),
    _entry("admin", "Audit log", "audit_log", "core.view_auditentry"),
    _entry("admin", "System administration", "admin:index", "superuser"),
]

CORE_NEEDS_YOU = ["sara.core.shell.suggested_parents", "sara.core.shell.capture_next_visit"]


def suggested_parents(user):
    """Active assets with no parent that have a suggested container (spec 5a.4)."""
    if not user.has_perm("core.change_asset"):
        return []
    from . import containers
    from .models import Asset

    assets = Asset.objects.filter(status=Asset.Status.ACTIVE, parent__isnull=True).select_related("location")
    n = containers.count_with_suggestion(assets)
    if not n:
        return []
    from django.urls import reverse

    return [{
        "kind": "suggest",
        "label": f"{n} asset(s) have a suggested parent container",
        "url": reverse("assets"),
    }]


def capture_next_visit(user):
    """The Home tile of 4a9 A4: how many active assets need capture on the next visit."""
    from django.urls import reverse

    from .capture_views import count_for_user

    n = count_for_user(user)
    if not n:
        return []
    return [{"kind": "due", "label": f"{n} asset(s) need details captured on the next visit",
             "url": reverse("capture_next_visit")}]
