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
    _entry("setup", "Manufacturers", "admin:core_manufacturer_changelist", "core.view_manufacturer"),
    _entry("setup", "Severity scales", "severity_scales", "core.view_severityscale"),
    _entry("setup", "Technicians", "technicians", "core.view_technician"),
    _entry("setup", "Company details", "company_details", "core.view_companydetails"),
    _entry("contracts", "Clients", "admin:core_client_changelist", "core.view_client"),
    _entry("contracts", "Client class codes", "admin:core_clientclasscode_changelist", "core.view_clientclasscode"),
    _entry("contracts", "Contracts", "admin:core_contract_changelist", "core.view_contract"),
    _entry("contracts", "Sites", "admin:core_site_changelist", "core.view_site"),
    _entry("contracts", "Locations", "admin:core_location_changelist", "core.view_location"),
    _entry("contracts", "Assets", "admin:core_asset_changelist", "core.view_asset"),
    _entry("admin", "Users", "admin:auth_user_changelist", "auth.view_user"),
    _entry("admin", "Audit log", "admin:core_auditentry_changelist", "core.view_auditentry"),
    _entry("admin", "System administration", "admin:index", "superuser"),
]

CORE_NEEDS_YOU = ["sara.core.shell.suggested_parents"]


def suggested_parents(user):
    """Active assets with no parent that have a suggested container (spec 5a.4)."""
    if not user.has_perm("core.change_asset"):
        return []
    from . import containers
    from .models import Asset

    assets = Asset.objects.filter(status=Asset.Status.ACTIVE, parent__isnull=True).select_related("location")
    n = sum(1 for a in assets if containers.suggest_parents(a))
    if not n:
        return []
    from django.urls import reverse

    return [{
        "kind": "suggest",
        "label": f"{n} asset(s) have a suggested parent container",
        "url": reverse("admin:core_asset_changelist"),
    }]
